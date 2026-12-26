"""Devoted Partner runner.

- The game keeps one shared friendship / romance value per pair of Sims. That shared value stays exactly as in
  the base game and stands for the object of devotion's feelings.
- The devoted Sim's own feelings are a separate 忠诚值 (devotion, 0-100) kept here: it rises whenever the shared
  values between the two rise (romance fully, friendship by half) and never falls.
- When a pair is set up, the devoted Sim ends every other romance (marriage, engagement, dating): those
  relationships are reset to zero; leaving a spouse also brings guilt and sadness. Romance with anyone but the
  object of devotion is kept at zero, so nobody else stays a romantic interest, and Lovestruck attraction to others
  is kept at most neutral.
- When the object of devotion gets a new partner, is intimate with someone else or expects a child with someone
  else, the devoted Sim gets jealous and, a while later, urges them to end it. The player decides for a Sim in
  the active household; anyone else decides by chance, weighted by their own feelings.
- While the devoted Sim is jealous, romance between the two does not fall (the game, and WickedWhims, take a lot of
  it away every time cheating is seen, down to zero).
- At devotion 100 the devoted Sim proposes and the player answers; after a yes come the proposal
  and the game's own ceremony (vows, rings, kiss) on the spot, whatever their relationship or the object's other
  partners (only adults who are not family). When turned down they ask again a
  month later. In a save from an earlier version with devotion already at 100 they propose the next day. They always accept a proposal from their object of devotion (social.py).
- Each time the devoted Sim meets a rival (a partner of the object, or someone the object was intimate or had a
  child with) there is a 3% chance of a fight, and the player is asked whether to stop it. Once stopped, the devoted
  Sim never fights a rival again.
"""
import random
import time

import alarms
import date_and_time
import services

from simkit_core import external_ui, game, log, registry
from simkit_devoted import attraction, block, config, rel, social

MODULE_ID = 'devoted'
TICK_MINUTES = 2
URGE_DELAY_MINUTES = 120
URGE_AGAIN_MINUTES = 24 * 60
MAX_URGES = 3
FRIENDSHIP_SHARE = 0.5
MAX_EVENTS_KEPT = 300
JEALOUS_MINUTES = 120        # after the last thing seen, on top of the game's jealousy moodlets
PROPOSE_AT = 99.5            # shown as 100
PROPOSE_AGAIN_MINUTES = 24 * 60           # not answered, or the wedding did not work out
REFUSED_MINUTES = 30 * 24 * 60            # turned down: a month
WEDDING_AGAIN_MINUTES = 60
WEDDING_TRIES = 6
FIGHT_CHANCE = 0.03
MEET_DISTANCE = 5.0
MEET_AGAIN_MINUTES = 60      # apart for this long: seeing each other again is a new meeting


def pair_key(d_id, o_id):
    return '{}:{}'.format(d_id, o_id)


def _now_minutes():
    try:
        now = services.time_service().sim_now
        return int(now.absolute_days()) * 1440 + int(now.hour()) * 60 + int(now.minute())
    except Exception:
        return 0


def object_accepts_chance(feel_to_devoted, feel_to_other):
    """Chance that the object of devotion agrees to leave the other Sim (5%-95%)."""
    p = 0.5 + (feel_to_devoted - feel_to_other) / 200.0
    return max(0.05, min(0.95, p))


def view_rows(st, d_name, o_name):
    """What the settings page shows under a pair: the loyalty meter as a bar, then the shared relationship."""
    devotion = round(float(st.get('devotion', 0.0)), 1)
    return [
        {'label': '{} 对 {} 的忠诚值'.format(d_name, o_name), 'value': '{:.0f} / 100'.format(devotion), 'percent': devotion},
        {'label': '{} → {}'.format(o_name, d_name),
         'value': '友谊 {:.0f} · 浪漫 {:.0f}'.format(float(st.get('fri', 0.0)), float(st.get('rom', 0.0)))},
    ]


def _feel(fri_rom):
    return (fri_rom[0] + fri_rom[1]) / 2.0


def _occupied(sim):
    """Asleep, in the bathroom or in the middle of something intimate."""
    for si, running in game.sim_interactions(sim):
        name = game.affordance_name(getattr(si, 'affordance', None)).lower()
        if running and (any(w in name for w in ('sleep', 'nap', 'toilet', 'shower', 'bath')) or rel.is_intimate_name(name)):
            return True
    return False


def _free(sim):
    """Nothing the player told them to do is running or waiting either."""
    return not _occupied(sim) and not any(game.is_user_directed(si) for si, _running in game.sim_interactions(sim))


def _near(a, b):
    """In the same room and close to each other."""
    return game.distance(a, b) <= MEET_DISTANCE and game.room_id(a) == game.room_id(b)


class DevotedRunner:

    def __init__(self):
        self.alarm = None
        self.state = None
        self._mini_last = None
        self._mini_at = 0.0
        self._view_last = None
        self._met = {}         # (devoted, object, rival) -> last minute they were together

    # ---- lifecycle ----
    def start(self):
        self.stop()
        if not registry.is_module_enabled(MODULE_ID):
            return
        self.state = config.load_state()
        self.state.setdefault('pairs', {})
        for st in self.state['pairs'].values():
            for u in st.get('urges', []):
                u.pop('asking', None)   # a question left open when the game was closed is asked again
        self.alarm = alarms.add_alarm(self, date_and_time.create_time_span(minutes=TICK_MINUTES), self._on_alarm, repeating=True)
        log.info('[devoted] started')

    def stop(self):
        if self.alarm is not None:
            try:
                alarms.cancel_alarm(self.alarm)
            except Exception:
                pass
            self.alarm = None
            self._mini_last = []
            config.save_mini({'title': '忠诚伴侣', 'updated_at': time.time(), 'rows': []})

    def on_config_changed(self):
        """New or removed pairs take effect at once (also while the game is paused)."""
        if self.alarm is None:
            return
        try:
            self.tick()
        except Exception:
            log.error('[devoted] apply after settings change failed')

    def _on_alarm(self, _handle):
        try:
            self.tick()
        except Exception:
            log.error('[devoted] tick failed')

    # ---- helpers ----
    def _pair_state(self, d, o):
        if self.state is None:
            self.state = {'pairs': {}}
        pairs = self.state.setdefault('pairs', {})
        return pairs.setdefault(pair_key(d['id'], o['id']), {})

    def _notify(self, text):
        try:
            external_ui.notify('忠诚伴侣', text)
        except Exception:
            pass

    # ---- main loop ----
    def tick(self):
        now = _now_minutes()
        live_pairs = {}
        view = {}
        calm = set()
        for d, o in config.pairs():
            st = self._pair_state(d, o)
            di = rel.sim_info(d['id'])
            oi = rel.sim_info(o['id'])
            if di is not None and oi is not None:
                d['name'] = game.sim_name(di) or d['name']
                o['name'] = game.sim_name(oi) or o['name']
                if not st.get('setup_done'):
                    self._setup(st, di, oi)
                else:
                    self._keep_faithful(di, oi)
                self._rivals(st, di, oi)
                self._watch_object(st, di, oi, now)
                self._hold_romance(st, di, oi, now)
                self._update_devotion(st, di, oi)
                attraction.sweep(di.sim_id, oi.sim_id)
                for other_id in rel.clear_romance_with_others(di, oi.sim_id):
                    log.info('[devoted] romance between {} and {} reset to zero'.format(game.sim_name(di), other_id))
                self._run_urges(st, di, oi, now)
                self._maybe_propose(st, di, oi, now)
                self._meet_rivals(st, di, oi, now)
                if st.get('calmed'):
                    calm.update(frozenset((di.sim_id, x)) for x in self._rivals(st, di, oi))
            st['devoted_name'] = d['name']
            st['object_name'] = o['name']
            live_pairs[pair_key(d['id'], o['id'])] = True
            if st.get('setup_done'):
                view[pair_key(d['id'], o['id'])] = view_rows(st, d['name'], o['name'])
        block.calm_pairs = calm
        self.state['updated_at'] = time.time()
        self.state['active_pairs'] = sorted(live_pairs)
        config.save_state(self.state)
        if view != self._view_last:
            self._view_last = view
            config.save_view({'updated_at': time.time(), 'items': view})
        try:
            self.backstop()
        except Exception:
            game.warn_once('dv_backstop', '[devoted] backstop failed')

    def _setup(self, st, di, oi):
        """First look at a new pair: leave every other partner, start the devotion meter."""
        left_spouse = False
        for pid in rel.romantic_partner_ids(di):
            if pid == oi.sim_id:
                continue
            pi = rel.sim_info(pid)
            if pi is None:
                continue
            if rel.end_romance(di, pi, reset=True):
                left_spouse = True
                self._notify('{} 心怀愧疚，和 {} 离婚了。'.format(game.sim_name(di), game.sim_name(pi)))
            else:
                self._notify('{} 和 {} 分手了。'.format(game.sim_name(di), game.sim_name(pi)))
        if left_spouse:
            rel.add_buff(di, rel.GUILT_BUFF)
            rel.add_buff(di, rel.SAD_BUFF)
        f, r = rel.scores(di, oi.sim_id)
        st['fri'], st['rom'] = f, r
        st['devotion'] = max(0.0, min(100.0, r))
        st['known_partners'] = sorted(rel.romantic_partner_ids(oi) - {di.sim_id})
        st.setdefault('events_seen', [])
        st.setdefault('urges', [])
        st['setup_done'] = True
        st['propose_from'] = 0
        log.info('[devoted] {} is now devoted to {} (devotion {:.0f})'.format(
            game.sim_name(di), game.sim_name(oi), st['devotion']))

    def _keep_faithful(self, di, oi):
        """Should the devoted Sim somehow get another partner, that romance ends at once."""
        for pid in rel.romantic_partner_ids(di):
            if pid == oi.sim_id:
                continue
            pi = rel.sim_info(pid)
            if pi is not None:
                rel.end_romance(di, pi, reset=True)

    def _update_devotion(self, st, di, oi):
        f, r = rel.scores(di, oi.sim_id)
        gain = max(0.0, r - float(st.get('rom', r))) + FRIENDSHIP_SHARE * max(0.0, f - float(st.get('fri', f)))
        st['devotion'] = min(100.0, float(st.get('devotion', 0.0)) + gain)
        st['fri'], st['rom'] = f, r

    # ---- jealousy ----
    def _event(self, st, di, oi, kind, other_info, now, day_key=''):
        st['jealous_at'] = now
        key = '{}:{}{}'.format(kind, other_info.sim_id, day_key)
        seen = st.setdefault('events_seen', [])
        if key in seen:
            return
        seen.append(key)
        del seen[:-MAX_EVENTS_KEPT]
        rivals = st.setdefault('rivals', [])
        if kind != 'partner' and other_info.sim_id not in rivals:
            rivals.append(other_info.sim_id)
        rel.add_buff(di, rel.JEALOUS_BUFF)
        what = {'partner': '和 {} 在一起了', 'intimate': '和 {} 亲热', 'baby': '和 {} 有了孩子'}[kind].format(
            game.sim_name(other_info))
        self._notify('{} 看到 {} {}，醋意大发。'.format(game.sim_name(di), game.sim_name(oi), what))
        log.info('[devoted] {} is jealous: {} {}'.format(game.sim_name(di), game.sim_name(oi), kind))
        urges = st.setdefault('urges', [])
        if not any(u.get('other_id') == other_info.sim_id for u in urges):
            urges.append({'other_id': other_info.sim_id, 'kind': kind, 'due': now + URGE_DELAY_MINUTES, 'count': 0})

    def _watch_object(self, st, di, oi, now):
        d_id = di.sim_id
        partners = rel.romantic_partner_ids(oi) - {d_id}
        known = set(st.get('known_partners', []))
        for pid in partners - known:
            pi = rel.sim_info(pid)
            if pi is not None:
                self._event(st, di, oi, 'partner', pi, now)
        st['known_partners'] = sorted(partners)
        if known - partners:       # broke up: no longer a rival
            st['rivals'] = [x for x in st.get('rivals', []) if x not in known - partners]

        pp = rel.pregnancy_partner_id(oi)
        if pp and pp != d_id:
            pi = rel.sim_info(pp)
            if pi is not None:
                self._event(st, di, oi, 'baby', pi, now)
        osim = None
        for sim in game.instanced_sims():
            if sim.sim_id == oi.sim_id:
                osim = sim
            elif sim.sim_id != d_id and rel.pregnancy_partner_id(sim.sim_info) == oi.sim_id:
                self._event(st, di, oi, 'baby', sim.sim_info, now)
        if osim is not None:
            day = ':d{}'.format(now // 1440)
            for si, running in game.sim_interactions(osim):
                if not running or not rel.is_intimate_name(game.affordance_name(getattr(si, 'affordance', None))):
                    continue
                for other in rel.si_other_sims(si, osim):
                    if other.sim_id != d_id:
                        self._event(st, di, oi, 'intimate', other.sim_info, now, day)

    def _run_urges(self, st, di, oi, now):
        urges = st.setdefault('urges', [])
        for u in list(urges):
            if u.get('due', 0) > now or u.get('asking'):
                continue
            other = rel.sim_info(u.get('other_id'))
            if other is None:
                urges.remove(u)
                continue
            u['count'] = int(u.get('count', 0)) + 1
            self._urge(st, di, oi, other, u)

    def _urge(self, st, di, oi, other, u):
        d_name, o_name, x_name = game.sim_name(di), game.sim_name(oi), game.sim_name(other)

        def answer(accepted):
            u.pop('asking', None)
            urges = st.setdefault('urges', [])
            if accepted:
                if other.sim_id in rel.romantic_partner_ids(oi):
                    rel.end_romance(oi, other, reset=False)
                st['rivals'] = [x for x in st.get('rivals', []) if x != other.sim_id]
                self._notify('{} 答应了 {} 的请求，和 {} 断绝了关系。'.format(o_name, d_name, x_name))
                if u in urges:
                    urges.remove(u)
            else:
                self._notify('{} 拒绝了 {}，不愿离开 {}。'.format(o_name, d_name, x_name))
                still = other.sim_id in rel.romantic_partner_ids(oi)
                if still and u.get('count', 0) < MAX_URGES:
                    u['due'] = _now_minutes() + URGE_AGAIN_MINUTES
                elif u in urges:
                    urges.remove(u)
            log.info('[devoted] {} {} the plea to leave {}'.format(o_name, 'accepted' if accepted else 'refused', x_name))

        text = '{} 恳求 {} 和 {} 分开。{} 要答应吗？'.format(d_name, o_name, x_name, o_name)
        if rel.in_active_household(oi):
            u['asking'] = True
            if rel.ask_yes_no(oi, '忠诚伴侣', text, '答应', '拒绝', answer):
                return
            u.pop('asking', None)
        p = object_accepts_chance(_feel(rel.scores(oi, di.sim_id)), _feel(rel.scores(oi, other.sim_id)))
        answer(random.random() < p)

    def _hold_romance(self, st, di, oi, now):
        """Romance lost because the devoted Sim is jealous comes back; breaking up still counts."""
        together = oi.sim_id in rel.romantic_partner_ids(di)
        broke_up = bool(st.get('together')) and not together
        st['together'] = together
        before = st.get('rom')
        if before is None or broke_up:
            return
        jealous = rel.is_jealous(di) or now - st.get('jealous_at', -JEALOUS_MINUTES) < JEALOUS_MINUTES
        if jealous and rel.scores(di, oi.sim_id)[1] < float(before):
            rel.set_romance(di, oi.sim_id, float(before))
            log.info('[devoted] kept romance between {} and {} at {:.0f}'.format(game.sim_name(di), game.sim_name(oi), before))

    # ---- proposing ----
    def _maybe_propose(self, st, di, oi, now):
        if rel.spouse_id(di) == oi.sim_id:
            st.pop('wedding', None)
            return
        ready = float(st.get('devotion', 0.0)) >= PROPOSE_AT
        if 'propose_from' not in st:       # saved by an earlier version
            st['propose_from'] = (now // 1440 + 1) * 1440 if ready else 0
            if st.get('proposed_at') is not None and not rel.engaged(di, oi):
                st['refused_at'] = st['proposed_at']      # 1.1.0 proposed on their own and was turned down
        sims = {s.sim_id: s for s in game.instanced_sims()}
        dsim, osim = sims.get(di.sim_id), sims.get(oi.sim_id)
        if dsim is None or osim is None or not _free(dsim) or not _free(osim):
            return
        if st.get('wedding'):
            self._wedding_step(st, di, oi, dsim, osim, now)
            return
        if not ready or now < st['propose_from']:
            return
        for key, wait in (('proposed_at', PROPOSE_AGAIN_MINUTES), ('refused_at', REFUSED_MINUTES)):
            if st.get(key) is not None and now - st[key] < wait:
                return
        if not rel.can_marry(di, oi):
            return
        d_name, o_name = game.sim_name(di), game.sim_name(oi)

        def answer(accepted):
            log.info('[devoted] {} {} the proposal of {}'.format(o_name, 'accepted' if accepted else 'refused', d_name))
            if not accepted:
                st['refused_at'] = _now_minutes()
                return
            for a, other, was_married in rel.leave_others(di, oi):
                self._notify('{} 和 {} {}了。'.format(game.sim_name(a), game.sim_name(other), '离婚' if was_married else '分手'))
            st['wedding'] = {'tries': 0, 'next': 0}
            self._maybe_propose(st, di, oi, _now_minutes())

        if rel.ask_yes_no(di, '忠诚伴侣', '{} 向 {} 求婚，要答应吗？'.format(d_name, o_name), '答应', '拒绝', answer):
            st['proposed_at'] = now

    def _wedding_step(self, st, di, oi, dsim, osim, now):
        """The proposal, then the ceremony. One that was interrupted is started again, a few times."""
        w = st['wedding']
        if social.in_ceremony(dsim) or social.in_ceremony(osim):
            return
        stage = 'ceremony' if rel.engaged(di, oi) else 'proposal'
        if stage == w.get('stage') and now < w['next']:
            return
        if w['tries'] >= WEDDING_TRIES:
            st.pop('wedding')
            log.info('[devoted] the wedding of {} and {} was given up'.format(game.sim_name(di), game.sim_name(oi)))
            return
        start = social.ceremony if stage == 'ceremony' else social.propose
        if start(dsim, osim) is not None:
            w.update(stage=stage, tries=w['tries'] + 1, next=now + WEDDING_AGAIN_MINUTES)
            log.info('[devoted] {} of {} and {} started'.format(stage, game.sim_name(di), game.sim_name(oi)))

    # ---- meeting a rival ----
    def _rivals(self, st, di, oi):
        if 'rivals' not in st:         # saved by an earlier version
            old = [e.split(':') for e in st.get('events_seen', [])]
            st['rivals'] = sorted({int(p[1]) for p in old if p[0] in ('intimate', 'baby')})
        return (set(st['rivals']) | rel.romantic_partner_ids(oi)) - {di.sim_id, oi.sim_id}

    def _meet_rivals(self, st, di, oi, now):
        if st.get('calmed'):
            return
        rivals = self._rivals(st, di, oi)
        sims = {s.sim_id: s for s in game.instanced_sims()}
        dsim = sims.get(di.sim_id)
        if dsim is None or _occupied(dsim):
            return
        for x_id in sorted(rivals):
            xsim = sims.get(x_id)
            if xsim is None or _occupied(xsim) or not _near(dsim, xsim):
                continue
            key = (di.sim_id, oi.sim_id, x_id)
            last = self._met.get(key)
            self._met[key] = now
            if last is not None and now - last < MEET_AGAIN_MINUTES:
                continue
            if random.random() < FIGHT_CHANCE:
                self._fight(st, di, oi, dsim, xsim)
                return

    def _fight(self, st, di, oi, dsim, xsim):
        inter = social.fight(dsim, xsim)
        if inter is None:
            return
        d_name, x_name = game.sim_name(di), game.sim_name(xsim.sim_info)
        log.info('[devoted] {} fights {}'.format(d_name, x_name))

        def answer(stop):
            if not stop:
                return
            st['calmed'] = True
            block.calm_pairs = block.calm_pairs | {frozenset((di.sim_id, x)) for x in self._rivals(st, di, oi)}
            social.stop_fight(inter)
            if random.random() >= 0.5 or not rel.add_buff(di, rel.CALM_BUFF):
                rel.add_buff(di, rel.GUILT_BUFF)
            rel.notify_from(di, '{}知道自己要学会接受这一切，ta不能要求{}也同样保持忠诚'.format(d_name, game.sim_name(oi)))
            config.save_state(self.state)

        rel.ask_yes_no(di, '忠诚伴侣', '{}和{}为什么要这么做！制止他们？'.format(d_name, x_name), '制止', '不制止', answer)

    # ---- mini-panel: only the devotion meter, only while the player controls the devoted Sim ----
    def mini_rows(self, active_id):
        if active_id is None or self.state is None:
            return []
        for d, o in config.pairs():
            if d['id'] != active_id:
                continue
            st = self.state.get('pairs', {}).get(pair_key(d['id'], o['id']))
            if not st or not st.get('setup_done'):
                return []
            devotion = round(float(st.get('devotion', 0.0)), 1)
            return [{'label': '{} 对 {} 的忠诚值'.format(st.get('devoted_name') or d['name'], st.get('object_name') or o['name']),
                     'value': '{:.0f} / 100'.format(devotion), 'percent': devotion}]
        return []

    def write_mini(self):
        """Called every real second (also while paused). Rewrites the file when it changes, else every 3 s."""
        if self.alarm is None:
            return
        sim = game.active_sim()
        rows = self.mini_rows(getattr(sim, 'sim_id', None) if sim is not None else None)
        now = time.time()
        if rows == self._mini_last and now - self._mini_at < 3.0:
            return
        self._mini_last, self._mini_at = rows, now
        config.save_mini({'title': '忠诚伴侣', 'updated_at': now, 'rows': rows})

    # ---- backstop: cancel romance with others that slipped past the interaction test ----
    def backstop(self):
        if not block.devoted_map():
            return
        for sim in game.instanced_sims():
            for si, _running in game.sim_interactions(sim):
                name = game.affordance_name(getattr(si, 'affordance', None))
                if not rel.is_romantic_name(name):
                    continue
                for other in rel.si_other_sims(si, sim):
                    if block.forbidden_pair(sim.sim_id, other.sim_id):
                        game.cancel(si, 'SimKit devoted: only loves their chosen partner')
                        log.info('[devoted] cancelled {} between {} and {}'.format(
                            name, game.sim_name(sim.sim_info), game.sim_name(other.sim_info)))
                        break


RUNNER = DevotedRunner()
