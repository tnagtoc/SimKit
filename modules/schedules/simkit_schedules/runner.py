"""Runs every Sim minute (by default): works out each Sim's scheduled task and makes it happen."""
import weakref

import alarms
import date_and_time
import services

from simkit_core import game, log
from simkit_schedules import activities, beds, classify, config, i18n, schedule, store, university, work

MAX_PUSH_TRIES_PER_TICK = 4
MAX_EAT_SCAN_PER_TICK = 12
MAX_EAT_PUSHES_PER_TICK = 4
NO_FOOD_RECHECK_TICKS = 30     # an object that is not food (a wall lamp, a chair) is looked at again this often
NEED_FULL = 0.8
NEED_RESUME = 0.75
NEED_MAX = 0.98
NEED_LOW = 0.3
BABY_HUNGER_CRITICAL = 0.15
BLADDER_URGENT = 0.25          # the game's own bar is in the red from here
NEED_URGENT = 0.15
TEND_TRIES = 3
TEND_WAIT_TICKS = 20
TEND_NOTES = {'bladder': 'using toilet', 'eat': 'going to eat because hungry',
              'sleep': 'sleeping because exhausted', 'shower': 'showering because filthy'}
STUCK_TICKS = 20


def _pos_key(sim):
    """Where the Sim stands, to the nearest half metre (None if unknown)."""
    try:
        p = sim.position
        return (round(float(p.x) * 2), round(float(p.z) * 2), getattr(sim, 'level', None))
    except Exception:
        return None
# After a forced, window-only sleep ends: keep checking this many ticks that the Sim really got up.
WAKE_FOLLOWUP_TICKS = 15
# How long (ticks) a Sim keeps waiting for their own bed before giving it up and picking another.
OWN_BED_PATIENCE = 30
# After a grab step finishes, wait this many ticks for the game to start eating the food in hand.
GRAB_TO_EAT_WAIT = 4
# Never announce a block start that was crossed during a jump in time bigger than this (loading, travel).
NOTIFY_MAX_GAP_MINUTES = 30

# Tasks that make sense to carry over if missed; sleep is strictly time-windowed so NEVER carries over.
CARRYABLE_TASKS = frozenset({'eat', 'shower', 'homework', 'work'} | set(activities.TASKS))

_GRAB_SERVING_HINTS = (
    'grab_serving',
    'grabserving',
    'generic_food_grab',
    'grab_plate',
    'grabplate',
    'wafflemaker_grab',
    'pressurecooker_grabserving',
    'buffettable_grab',
)


def _ordinal(n):
    return '{}{}'.format(n, {1: 'st', 2: 'nd', 3: 'rd'}.get(n if n < 20 else n % 10, 'th'))


class TaskState:

    def __init__(self, key, task, order, sched_name, mode):
        self.key = key
        self.task = task
        self.sched_name = sched_name
        self.order = order
        self.mode = mode
        self.status = 'pending'
        self.target_id = None
        self.target_part_id = None
        self.last_cand_key = None
        self.attempts = 0
        self.note = ''
        self.si = None
        self.extra_affs = set()
        self.failed_cands = set()
        self.failed_clear_tick = 0
        self.helper_id = None
        self.stuck_sig = None
        self.stuck_ticks = 0
        self.unstucks = 0
        self.toddler_last_name = ''
        self.toddler_bath_stage = False
        self.toddler_bath_done = False
        self.bed_blocked = False
        self.own_meal_done = False
        self.ate_consume = False
        self.eat_grab_ticks = 0
        self.grab_count = 0
        self.feed_affs = set()
        self.feeding_id = None
        self.feed_attempts = 0
        self.work_sent = False
        self.has_slept = False
        # Bed this Sim owns for the whole sleep block (kept while they get up for the toilet / food).
        self.bed_id = None
        self.bed_part_id = None
        self.bed_wait = 0
        self.grab_wait_until = 0
        # A need more pressing than this task, being seen to first
        self.tending = None
        self.tend_tries = 0
        self.tend_since = 0
        # Cooking / recreation / animal care / exercise (activities.py)
        self.begin_tick = 0
        self.step_wait_until = 0
        self.cooked = False
        self.had_fun = False
        self.did_chore = False
        self.chore = None
        self.chore_tries = {}
        # Every interaction seen for this task, to notice the player's cancel on any of them (e.g. bunk bed chains).
        self.seen_sis = weakref.WeakSet()


class ShowerLine:
    """Who showers where, and in which order."""

    def __init__(self):
        self.lines = {}

    def clear(self):
        self.lines.clear()

    def remove(self, sim_id):
        for oid in list(self.lines):
            line = self.lines[oid]
            if sim_id in line:
                line.remove(sim_id)
            if not line:
                del self.lines[oid]

    def line_of(self, sim_id):
        for oid, line in self.lines.items():
            if sim_id in line:
                return oid, line.index(sim_id)
        return None, None

    def join(self, sim_id, shower_ids, distance=lambda oid: 0.0):
        self.remove(sim_id)
        if not shower_ids:
            return None
        best = min(shower_ids, key=lambda oid: (len(self.lines.get(oid, ())), distance(oid)))
        self.lines.setdefault(best, []).append(sim_id)
        return best

    def move_to_empty(self, sim_id, shower_ids):
        for oid in shower_ids:
            if not self.lines.get(oid):
                self.remove(sim_id)
                self.lines[oid] = [sim_id]
                return oid
        return None

    def held_for(self, shower_id):
        line = self.lines.get(shower_id)
        if line:
            return line[0]
        return None


class Runner:

    def __init__(self):
        self.alarm = None
        self.states = {}
        self._finished = {}
        self._pushed_sis = weakref.WeakSet()
        self._carry = {}
        self._tick_no = 0
        self._player_cook = {}
        self._eat_grab_tick = {}
        self._toilet_trip = {}
        self._stale_q = {}
        self._emergency_feed = {}
        self._sched_by_id = {}
        self.showers = ShowerLine()
        self.schedules = []
        self.errors = []
        self.any_autonomy_limits = False
        self._by_id = {}
        self._by_name = {}
        self._dirty = False
        self.classifier = classify.Classifier(config.DEFAULT_CONFIG['keywords'])
        self._no_food = {}      # object id -> tick at which to look at it for food again
        self._eat_affs = {}     # affordance -> could it be an eat interaction
        self._order = 0
        self._tick_cache = {}
        self._notified = set()
        self._logged = set()
        self._wake = {}
        self._last_clock = None
        self._fed_tick = {}
        self._fun_tick = -1

    def _is_pushed(self, si):
        try:
            return si in self._pushed_sis
        except TypeError:
            return False

    def _mark_pushed(self, si):
        try:
            self._pushed_sis.add(si)
        except TypeError:
            pass

    def reload(self, from_disk=True):
        """Re-read the schedules: from the file (game start / hot-reload), or from memory."""
        if from_disk:
            cfg, err = config.load()
        else:
            cfg = config.get()
            err = None
        self.states = {}
        self._finished = {}
        self._carry = {}
        self._player_cook = {}
        self._eat_grab_tick = {}
        self._toilet_trip = {}
        self._stale_q = {}
        self._emergency_feed = {}
        self._wake = {}
        self.showers.clear()
        if from_disk:
            self._pushed_sis = weakref.WeakSet()
        else:
            try:
                for sim in game.instanced_sims():
                    for si, is_running in list(game.sim_interactions(sim)):
                        if not is_running and self._is_pushed(si):
                            game.cancel(si, 'SimSchedules: settings changed')
            except Exception:
                pass
        self.schedules, self.errors = schedule.parse_schedules(cfg.get('schedules'))
        self._sched_by_id = {s.id: s for s in self.schedules}
        self._by_id = {}
        self._by_name = {}
        for s in self.schedules:
            for mid in s.member_ids:
                self._by_id.setdefault(mid, []).append(s)
            for n in s.member_names:
                self._by_name.setdefault(n, []).append(s)
        self.any_autonomy_limits = any(s.enabled and s.blocked_categories() for s in self.schedules)
        if err:
            self.errors.insert(0, err)
        self.classifier = classify.Classifier(cfg.get('keywords', {}))
        self._no_food = {}
        self._eat_affs = {}
        try:
            i18n.set_language(cfg.get('settings', {}).get('language', 'auto'))
        except Exception:
            pass
        try:
            from simkit_schedules import autonomy_block
            autonomy_block.clear_cache()
        except Exception:
            pass
        try:
            from simkit_schedules import eat_table
            eat_table.apply(bool(cfg.get('settings', {}).get('eat_at_table', False)))
        except Exception:
            pass
        try:
            from simkit_core import hotkey
            hotkey.HOTKEY.configure()
        except Exception:
            pass
        for e in self.errors:
            log.info('config problem: ' + e)
        log.info('loaded {} schedule(s)'.format(len(self.schedules)))
        try:
            from simkit_core import external_ui
            external_ui.write_live_state(force=True)
        except Exception:
            pass
        return self.errors

    def start(self):
        self.stop()
        self.showers.clear()
        for st in self.states.values():
            st.target_id = None
        minutes = max(1, int(config.settings().get('check_every_sim_minutes', 1)))
        self.alarm = alarms.add_alarm(self, date_and_time.create_time_span(minutes=minutes), self._on_alarm, repeating=True)
        log.info('started; checking every {} Sim minute(s)'.format(minutes))

    def stop(self):
        if self.alarm is not None:
            try:
                alarms.cancel_alarm(self.alarm)
            except Exception:
                pass
            self.alarm = None

    def _on_alarm(self, _handle):
        try:
            self.tick()
        except Exception:
            log.error('tick failed')

    def schedules_for(self, sim):
        """All schedules this Sim belongs to, in the order they are listed."""
        name = game.sim_name(sim.sim_info)
        norm = schedule.norm_name(name)
        out = []
        by_name = False
        for s in self.schedules:
            if sim.sim_id in s.member_ids:
                out.append(s)
            elif norm in s.member_names:
                out.append(s)
                by_name = True
        if by_name and store.fill_member_id(config.get(), sim.sim_id, name):
            self._dirty = True
        return out

    def schedule_for(self, sim):
        ss = self.schedules_for(sim)
        return ss[0] if ss else None

    def quick_meals_allowed(self, sim):
        """True only if NO enabled schedule for this Sim turns off cooking autonomy."""
        for sch in self.schedules_for(sim):
            if sch.enabled and not sch.autonomy_on('cooking'):
                return False
        return True

    def active_category(self, sim_id):
        st = self.states.get(sim_id)
        if st and st.status not in ('done', 'skipped', 'cancelled', 'gave_up'):
            return st.task
        return None

    def is_claimed_by_higher_priority(self, sim_id):
        try:
            from simkit_core import registry
            return registry.is_sim_claimed(sim_id, min_priority=100, exclude_mod='schedules')
        except Exception:
            return False

    def is_emergency_feeder(self, sim_id):
        for entry in self._emergency_feed.values():
            if entry.get('helper_id') == sim_id:
                return True
        return False

    def has_critical_hungry_baby(self, sim, target=None):
        """True if target (when it is an infant/toddler) or ANY household infant/toddler has Hunger < 15%."""
        try:
            t_info = getattr(target, 'sim_info', None) if target is not None else None
            if t_info is not None and (game.is_infant(t_info) or game.is_toddler(t_info)):
                pct = game.motive_percent(t_info, 'motive_Hunger')
                return pct is not None and pct < BABY_HUNGER_CRITICAL
        except Exception:
            pass
        return bool(self._hungry_toddlers(sim))

    def in_required_sleep(self, sim_id):
        st = self.states.get(sim_id)
        if not (st and st.task == 'sleep' and st.mode == 'require'
                and not self._is_carry_key(st.key)
                and st.status not in ('done', 'skipped', 'cancelled')):
            return False
        # Do not block the assigned parent/caregiver while they are getting up to feed a <15% hungry infant/toddler
        # or claimed by a higher-priority module (e.g. Better Baby Care)!
        if st.feed_affs or st.feeding_id is not None or self.is_emergency_feeder(sim_id) or self.is_claimed_by_higher_priority(sim_id):
            return False
        return True

    def in_active_suggest_sleep(self, sim_id):
        st = self.states.get(sim_id)
        if not (st and st.task == 'sleep' and st.mode == 'suggest'
                and st.status == 'running'
                and not self._is_carry_key(st.key)):
            return False
        if st.feed_affs or st.feeding_id is not None or self.is_emergency_feeder(sim_id) or self.is_claimed_by_higher_priority(sim_id):
            return False
        return True

    def in_required_task(self, sim_id):
        """Return active forced task name ('eat', 'shower', 'sleep', 'homework', 'work') if this Sim
        must complete their own forced block right now (and is not acting as a scheduled or emergency helper)."""
        st = self.states.get(sim_id)
        if not st or st.mode != 'require' or st.status in ('done', 'skipped', 'cancelled', 'gave_up'):
            return None
        if st.task == 'sleep' and self._is_carry_key(st.key):
            return None
        if self._is_helper_for_other(sim_id) or self.is_emergency_feeder(sim_id) or self.is_claimed_by_higher_priority(sim_id):
            return None
        return st.task

    def shower_held_for(self, obj_id):
        return self.showers.held_for(obj_id)

    def _sim_by_id(self, sim_id):
        for sim in game.instanced_sims():
            if sim.sim_id == sim_id:
                return sim
        return None

    def note_player_cook(self, sim_id):
        self._player_cook[sim_id] = getattr(self, '_tick_no', 0)

    def player_cook_recent(self, sim_id, window=45):
        t = self._player_cook.get(sim_id)
        if t is None:
            return False
        return (getattr(self, '_tick_no', 0) - t) <= window

    def note_eat_grab(self, sim_id):
        self._eat_grab_tick[sim_id] = getattr(self, '_tick_no', 0)

    def eat_grab_recent(self, sim_id, window=15):
        t = self._eat_grab_tick.get(sim_id)
        if t is None:
            return False
        return (getattr(self, '_tick_no', 0) - t) <= window

    def note_toilet_trip(self, sim_id):
        self._toilet_trip[sim_id] = getattr(self, '_tick_no', 0)

    def clear_toilet_trip(self, sim_id):
        self._toilet_trip.pop(sim_id, None)

    def in_toilet_trip(self, sim_id, window=20):
        t = self._toilet_trip.get(sim_id)
        if t is None:
            return False
        return (getattr(self, '_tick_no', 0) - t) <= window

    def _push_toilet(self, sim):
        """Find the nearest free toilet and push a use-toilet interaction when a sleeping Sim wakes with bladder < 15%."""
        is_tod = game.is_toddler(sim.sim_info)
        cands = []
        seen = set()
        for obj in game.lot_objects():
            if game.in_use(obj):
                continue
            for aff in game.object_affordances(obj, None):
                if classify.is_picker_affordance(aff):
                    continue
                name = game.affordance_name(aff)
                if not classify.is_toilet_interaction(name):
                    continue
                low = name.lower()
                if any(bad in low for bad in (
                    'clean', 'repair', 'upgrade', 'unclog', 'prank', 'sabotage', 'pet', 'dog', 'cat',
                    'vomit', 'throwup', 'throw_up', 'pregnancy', 'play', 'splash', 'drink', 'flush',
                    'scavenge', 'compost', 'talking', 'chat', 'social', 'browse', 'read',
                )):
                    continue
                if ('potty' in low or 'toddler' in low) and not is_tod:
                    continue
                if is_tod and 'potty' not in low and 'toddler' not in low:
                    continue
                prio = 0 if ('use' in low or 'urinal' in low or 'potty' in low) else 1
                key = (getattr(obj, 'id', id(obj)), aff)
                if key in seen:
                    continue
                seen.add(key)
                cands.append((prio, game.distance(sim, obj), obj, aff))
        cands.sort(key=lambda x: (x[0], x[1]))
        for _prio, _dist, obj, aff in cands[:6]:
            if self._push(sim, aff, obj):
                log.info('pushed urgent toilet: {} for {}'.format(
                    game.affordance_name(aff), game.sim_name(sim.sim_info)))
                return True
        return False

    def tick(self):
        # Hot-reload config immediately if edited in the external desktop UI
        if config.has_disk_changed():
            log.info('detected config change on disk; reloading')
            self.reload(from_disk=True)

        self._tick_cache = {}
        self._tick_no = getattr(self, '_tick_no', 0) + 1
        settings = config.settings()
        now = services.time_service().sim_now
        minute = now.hour() * 60 + now.minute()
        dow = int(now.day())
        abs_day = int(now.absolute_days())
        enabled = settings.get('schedules_enabled', True)
        finished_status = ('done', 'skipped', 'cancelled', 'gave_up')
        self._eat_budget = MAX_EAT_PUSHES_PER_TICK
        work_list = []
        present_scheds = set()

        for sim in game.instanced_sims():
            sid = sim.sim_id
            scheds = self.schedules_for(sim)
            for sch in scheds:
                present_scheds.add(sch.id)
            st = self.states.get(sid)
            if st is not None and st.status in finished_status:
                self._finished.setdefault(sid, set()).add(st.key)
                if self._is_carry_key(st.key):
                    self._drop_carry(sid, st.key)
            if (st is not None and st.status not in finished_status and not self._is_carry_key(st.key)
                    and not self._block_active_now(scheds, st.key, dow, minute, abs_day)):
                if self._can_carry(st, scheds, sim=sim):
                    self._remember_carry(sim, st)
                    st.key = (st.key[0], ('carry', st.key[1]), st.key[2], st.key[3], st.key[4])

            entry, bd, mode, chosen = None, None, None, None
            weak_choice = None
            if enabled and scheds:
                fin = self._finished.get(sid, ())
                done_search = False
                for sch in scheds:
                    if not sch.enabled:
                        continue
                    for cand, cbd in sch.active_blocks(dow, minute, abs_day):
                        cmode = sch.block_mode(cand)
                        ckey = (sch.id, cand.index, cbd, cand.task, cmode)
                        if ckey in fin:
                            continue
                        if cmode == 'require':
                            entry, bd, mode, chosen = cand, cbd, cmode, sch
                            weak_choice = None
                            done_search = True
                            break
                        if weak_choice is None:
                            weak_choice = (cand, cbd, cmode, sch)
                    if done_search:
                        break
                if entry is None and weak_choice is not None:
                    entry, bd, mode, chosen = weak_choice

            key = None
            task = None
            chosen_name = None
            if enabled and scheds:
                fin = self._finished.get(sid, ())
                req = None
                for ce in list(self._carry.get(sid, [])):
                    csid, cidx, cbd, ctask, cname, cmode = ce
                    if cmode != 'require':
                        continue
                    sch = self._sched_by_id.get(csid)
                    if sch is None or not sch.enabled:
                        continue
                    cblk = sch.block_by_index(cidx)
                    if cblk is None or not sch.block_carry_over(cblk):
                        continue
                    ckey = (csid, ('carry', cidx), cbd, ctask, 'require')
                    if ckey in fin:
                        continue
                    req = (ckey, ctask, cname, 'require', sch)
                    break
                if req is not None:
                    key, task, chosen_name, mode, chosen = req
                elif entry is not None:
                    key = (chosen.id, entry.index, bd, entry.task, mode)
                    task = entry.task
                    chosen_name = chosen.name
                else:
                    for ce in list(self._carry.get(sid, [])):
                        csid, cidx, cbd, ctask, cname, cmode = ce
                        if cmode != 'suggest':
                            continue
                        sch = self._sched_by_id.get(csid)
                        if sch is None or not sch.enabled:
                            continue
                        cblk = sch.block_by_index(cidx)
                        if cblk is None or not sch.block_carry_over(cblk):
                            continue
                        ckey = (csid, ('carry', cidx), cbd, ctask, 'suggest')
                        if ckey in fin:
                            continue
                        key, task, chosen_name, mode, chosen = ckey, ctask, cname, 'suggest', sch
                        break

            if st is not None and st.key != key:
                self._end_block(sim, st)
                del self.states[sid]
                st = None
            if key is None:
                continue
            if st is None:
                is_carry = self._is_carry_key(key)
                if not is_carry:
                    self._drop_carry_task(sid, chosen.id, task)
                st = TaskState(key, task, self._order, chosen_name, mode)
                st.begin_tick = self._tick_no
                self._order += 1
                self.states[sid] = st
            work_list.append((st.order, sid, sim, st))

        work_list.sort(key=lambda w: (w[0], w[1]))
        for sid in [s for s, st in self.states.items() if st.key[2] < abs_day - 2]:
            self.showers.remove(sid)
            del self.states[sid]
        for sid in list(self._finished):
            keep = {k for k in self._finished[sid] if k[2] >= abs_day - 2}
            if keep:
                self._finished[sid] = keep
            else:
                del self._finished[sid]
        for sid in list(self._carry):
            keep = [ce for ce in self._carry[sid] if ce[2] >= abs_day - 2]
            if keep:
                self._carry[sid] = keep
            else:
                del self._carry[sid]

        here = {sid for _, sid, _, st in work_list if st.task == 'shower'}
        for line in list(self.showers.lines.values()):
            for sid in list(line):
                if sid not in here:
                    self.showers.remove(sid)
        self._plan_showers(work_list)
        if enabled:
            self._dispatch_emergency_baby_feed(work_list)

        for _, sid, sim, st in work_list:
            try:
                self._handle(sim, st, settings)
                self._watchdog(sim, st)
            except Exception:
                log.error('failed handling {} for {}'.format(st.task, game.sim_name(sim.sim_info)))

        try:
            self._stale_queue_watchdog()
        except Exception:
            pass

        try:
            self._wake_watchdog()
        except Exception:
            pass

        # "现在是 XX 时间" is announced exactly when a block's start time is reached on the clock
        # (once per schedule block per day), never late because a Sim was still busy with something else,
        # never for carried-over catch-up tasks, and never for a block already running when the game loads.
        if enabled:
            try:
                self._notify_block_starts(minute, dow, abs_day, present_scheds)
            except Exception:
                game.warn_once('notify_clock', 'could not work out schedule notifications')
        else:
            self._last_clock = abs_day * 1440 + minute

        if self._dirty:
            self._dirty = False
            try:
                config.save()
            except Exception:
                log.error('could not save config')

        try:
            from simkit_schedules import autonomy_block
            autonomy_block.backstop(game.instanced_sims())
        except Exception:
            game.warn_once('backstop', 'autonomy backstop failed')

        try:
            from simkit_core import external_ui
            external_ui.write_live_state()
        except Exception:
            pass

    def _notify_block_starts(self, minute, dow, abs_day, present_scheds):
        now_abs = abs_day * 1440 + minute
        prev_abs = self._last_clock
        self._last_clock = now_abs
        if prev_abs is None or now_abs <= prev_abs or now_abs - prev_abs > NOTIFY_MAX_GAP_MINUTES:
            return
        self._notified = {k for k in self._notified if k[2] >= abs_day - 2}
        for sch in self.schedules:
            if not sch.enabled or sch.id not in present_scheds:
                continue
            for b in sch.blocks:
                for back in (1, 0):
                    day_abs = abs_day - back
                    day_dow = (dow - back) % 7
                    if day_dow not in b.days:
                        continue
                    start_abs = day_abs * 1440 + b.start
                    if not (prev_abs < start_abs <= now_abs):
                        continue
                    key = (sch.id, b.index, day_abs)
                    if key in self._notified:
                        continue
                    self._notified.add(key)
                    self._notify_start(sch.name, b.task)

    def _notify_start(self, sched_name, task):
        try:
            from simkit_core import external_ui
            external_ui.notify(i18n.L('notif_title'), i18n.L('notif_start', sched_name, i18n.L('act_' + task)))
        except Exception:
            game.warn_once('notify', 'could not show notification')

    def _shower_aff_valid_for(self, sim, aff):
        name = game.affordance_name(aff)
        if not name:
            return False
        toks = set(classify.tokens(name))
        age = game.age_name(sim.sim_info)
        is_ct = age in ('child', 'teen')
        is_yae = age in ('youngadult', 'adult', 'elder')
        if 'yae' in toks and not is_yae:
            return False
        if 'ct' in toks and not is_ct:
            return False
        if 'child' in toks and age != 'child':
            return False
        if 'toddler' in toks and age != 'toddler':
            return False
        return True

    def _shower_options(self, sim=None):
        age_key = game.age_name(sim.sim_info) if sim is not None else 'any'
        ckey = ('shower_objs', age_key)
        if ckey not in self._tick_cache:
            best = {}
            for rank, obj, aff in self._candidates('shower'):
                if sim is not None and not self._shower_aff_valid_for(sim, aff):
                    continue
                oid = getattr(obj, 'id', None)
                # Heavily penalize 'noprivacy' public wall showers so Sims never pick them over normal showers!
                aff_low = game.affordance_name(aff).lower()
                eff_rank = rank + (500 if 'noprivacy' in aff_low else 0)
                if oid not in best or eff_rank < best[oid][0]:
                    best[oid] = (eff_rank, obj, aff)
            self._tick_cache[ckey] = {oid: (o, a) for oid, (_, o, a) in best.items()}
        return self._tick_cache[ckey]

    def _plan_showers(self, work_list):
        new = []
        for _, _, sim, st in work_list:
            if (st.task != 'shower' or st.status in ('done', 'gave_up', 'skipped', 'cancelled')
                    or game.is_toddler(sim.sim_info) or self.showers.line_of(sim.sim_id)[0] is not None):
                continue
            pct = game.need_percent(sim, 'shower')
            if pct is not None and pct >= (NEED_FULL if st.mode == 'suggest' else NEED_MAX):
                continue
            new.append((sim, st))
        if not new:
            return
        for sim, st in new:
            options = self._shower_options(sim)
            oid = self.showers.join(sim.sim_id, list(options), lambda o: game.distance(sim, options[o][0]))
            st.target_id = oid
            if oid is None:
                st.status, st.note = 'waiting', 'no shower on this lot'

    def _handle_shower(self, sim, st, running, queued, give_up):
        sid = sim.sim_id
        if st.status in ('done', 'gave_up', 'skipped', 'cancelled'):
            return
        if game.is_toddler(sim.sim_info):
            return self._handle_toddler_shower(sim, st, running, queued, give_up)
        if running:
            st.status, st.note = 'running', ''
            st.si = running[0]
            return
        if queued:
            st.status, st.note = 'queued', 'on the way'
            return
        if st.status == 'running':
            # Past a FORCED shower window (carry-over): once the running shower ends, finish immediately
            # (NEVER start a brand-new shower outside the window!)
            if self._is_carry_key(st.key) and st.mode == 'require':
                st.status, st.note = 'done', ''
                self.showers.remove(sid)
                return
            # Inside a FORCED shower window: if interrupted mid-shower or still < 75% clean, resume showering!
            pct_now = game.need_percent(sim, 'shower')
            interrupted = bool(st.si is not None and getattr(st.si, 'has_been_canceled', False))
            if st.mode == 'require' and ((interrupted and (pct_now is None or pct_now < NEED_FULL)) or (pct_now is not None and pct_now < NEED_RESUME)):
                st.status, st.note = 'pending', 'resuming interrupted shower'
                st.si = None
            else:
                st.status, st.note = 'done', ''
                self.showers.remove(sid)
                return
        if self._is_carry_key(st.key) and st.mode == 'require':
            st.status, st.note = 'done', ''
            self.showers.remove(sid)
            return
        if st.status == 'queued':
            st.attempts += 1
            st.status = 'pending'
        pct = game.need_percent(sim, 'shower')
        if pct is not None and pct >= (NEED_FULL if st.mode == 'suggest' else NEED_MAX):
            st.status, st.note = 'skipped', 'not dirty'
            self.showers.remove(sid)
            return
        if self._block_others(sim, st):
            return
        if st.attempts >= give_up:
            st.status = 'gave_up'
            self.showers.remove(sid)
            log.info('gave up on shower for {} ({})'.format(game.sim_name(sim.sim_info), st.note))
            return
        options = self._shower_options(sim)
        oid, pos = self.showers.line_of(sid)
        if oid not in options:
            oid = self.showers.join(sid, list(options), lambda o: game.distance(sim, options[o][0]))
            st.target_id = oid
            if oid is None:
                st.status, st.note = 'waiting', 'no shower on this lot'
                return
            pos = self.showers.line_of(sid)[1]
        if pos > 0:
            moved = self.showers.move_to_empty(sid, list(options))
            if moved is None:
                st.status = 'waiting'
                st.note = '{} in line for a shower'.format(_ordinal(pos + 1))
                return
            oid = moved
            st.target_id = moved
        obj, aff = options[oid]
        if game.in_use(obj) or self._shower_room_busy(obj, options, sid):
            # Try moving to a fixture in a free bathroom if one exists
            free_oids = [o for o, (ob, _a) in options.items()
                         if o != oid and not game.in_use(ob) and not self._shower_room_busy(ob, options, sid)]
            moved = self.showers.move_to_empty(sid, free_oids) if free_oids else None
            if moved is not None:
                oid = moved
                st.target_id = moved
                obj, aff = options[oid]
            else:
                st.status, st.note = 'waiting', 'waiting for bathroom privacy'
                return
        if self._push(sim, aff, obj):
            st.status, st.note = 'queued', 'on the way'
            st.extra_affs.add(aff)
        else:
            st.attempts += 1
            st.status, st.note = 'pending', 'the game refused the shower'

    def _shower_room_busy(self, obj, options, exclude_sim_id):
        """Prevent two Sims from entering the SAME bathroom room to shower/bathe at the same time."""
        rid = game.room_id(obj)
        if not rid:
            return False
        for other_oid, (other_obj, _aff) in options.items():
            if other_obj is obj:
                continue
            if game.room_id(other_obj) == rid and game.in_use(other_obj):
                return True
        for other_sid, other_st in self.states.items():
            if other_sid == exclude_sim_id:
                continue
            if other_st.task == 'shower' and other_st.status in ('queued', 'running') and other_st.target_id in options:
                other_obj = options[other_st.target_id][0]
                if game.room_id(other_obj) == rid:
                    return True
        return False

    def _watchdog(self, sim, st):
        if st.status in ('done', 'skipped', 'cancelled', 'gave_up'):
            st.stuck_sig = None
            st.stuck_ticks = 0
            return
        running, queued = self._task_sis(sim, st)
        ints = list(game.sim_interactions(sim))
        all_run = [si for si, r in ints if r]
        mod_q = [si for si, r in ints if not r and self._is_pushed(si)]
        # A Sim who is still walking (to the bed, the plate, ...) is not stuck: their position is part of the
        # signature, so a long walk no longer gets its task cancelled and pushed again to another target.
        sig = (st.status, st.attempts, len(running), len(queued), len(all_run), len(mod_q), _pos_key(sim))
        if sig == st.stuck_sig:
            st.stuck_ticks += 1
        else:
            st.stuck_sig = sig
            st.stuck_ticks = 0
        # Each time the same task had to be unstuck, wait twice as long before doing it again (20, 40, 80, 160
        # sim minutes), so a Sim that cannot move does not get its task cancelled and pushed again every 20 minutes.
        if st.stuck_ticks < STUCK_TICKS * (2 ** min(getattr(st, 'unstucks', 0), 3)):
            return
        st.stuck_ticks = 0
        st.unstucks = getattr(st, 'unstucks', 0) + 1
        dropped = 0
        for si in mod_q:
            game.cancel(si, 'SimSchedules: stuck fix')
            dropped += 1
        if running:
            if dropped:
                log.info('cleared {} stuck queued action(s) for {}'.format(dropped, game.sim_name(sim.sim_info)))
            return
        if dropped:
            if st.last_cand_key is not None:
                st.failed_cands.add(st.last_cand_key)
                st.last_cand_key = None
            st.target_id = None
            st.target_part_id = None
            # A conversation (sim_Chat) keeps running at the same priority as the queued task, and during a forced
            # block the Sim may not leave it on their own: end it, or the task never starts.
            for si in all_run:
                if 'sim_chat' in game.affordance_name(getattr(si, 'affordance', None)).lower():
                    game.cancel(si, 'SimSchedules: unstuck chat')
            # Also break out of stuck bed/seat postures (e.g. super_Bed_CrossLegged) that block lying down
            if st.task == 'sleep':
                for si in all_run:
                    if not game.is_user_directed(si):
                        nm = game.affordance_name(getattr(si, 'affordance', None)).lower()
                        if 'bed' in nm or 'sit' in nm or 'crosslegged' in nm:
                            game.cancel(si, 'SimSchedules: unstuck posture')
        st.attempts += 1
        st.status = 'pending'
        if dropped:
            log.info('unstuck {} (dropped {} queued action(s))'.format(game.sim_name(sim.sim_info), dropped))

    def _stale_queue_watchdog(self):
        for sim in game.instanced_sims():
            sid = sim.sim_id
            try:
                ints = list(game.sim_interactions(sim))
            except Exception:
                continue
            runs = [si for si, r in ints if r]
            mq = [si for si, r in ints if not r and self._is_pushed(si)]
            if runs or not mq:
                self._stale_q.pop(sid, None)
                continue
            sig = (tuple(sorted(id(si) for si in mq)), _pos_key(sim))
            prev = self._stale_q.get(sid)
            ticks = prev[1] + 1 if prev and prev[0] == sig else 0
            self._stale_q[sid] = (sig, ticks)
            if ticks >= STUCK_TICKS:
                for si in mq:
                    game.cancel(si, 'SimSchedules: stale queue fix')
                self._stale_q.pop(sid, None)
                log.info('cleared a stuck queue for {}'.format(game.sim_name(sim.sim_info)))

    def _aff_matches(self, st, aff):
        if aff is None:
            return False
        if aff in st.extra_affs:
            return True
        name = game.affordance_name(aff)
        if st.task == 'eat':
            # Only actual eating / grabbing prepared food & leftovers counts as eating!
            return self.classifier.matches(name, 'eat')
        if st.task == 'sleep':
            return self.classifier.matches(name, 'sleep')
        if st.task in activities.TASKS:
            return activities.matches(st.task, aff)
        return self.classifier.matches(name, st.task)

    def _task_sis(self, sim, st):
        running = []
        queued = []
        for si, is_running in list(game.sim_interactions(sim)):
            if (self._aff_matches(st, getattr(si, 'affordance', None))
                    or (st.task == 'cooking' and activities.is_cooking_si(si))):
                (running if is_running else queued).append(si)
        if st.helper_id is not None and st.helper_id != sim.sim_id:
            helper = self._sim_by_id(st.helper_id)
            if helper is not None:
                for si, is_running in list(game.sim_interactions(helper)):
                    aff = getattr(si, 'affordance', None)
                    if aff in st.extra_affs or getattr(si, 'target', None) is sim:
                        (running if is_running else queued).append(si)
        return running, queued

    def _other_sis(self, sim, st):
        running, queued = self._task_sis(sim, st)
        keep = set(id(si) for si in running + queued)
        out = []
        for si, _r in list(game.sim_interactions(sim)):
            if id(si) in keep:
                continue
            # CRITICAL FIX: Ignore background idle/posture/chat SIs (like sim-stand, seating_Sit, sim_Chat)
            # so idle Sims are actually recognized as idle!
            if game.is_idle_or_posture(si):
                continue
            out.append(si)
        return out

    def _is_carry_key(self, key):
        return len(key) > 1 and isinstance(key[1], tuple)

    def _block_active_now(self, scheds, key, dow, minute, abs_day):
        for s in scheds:
            if s.id != key[0]:
                continue
            for b, bd in s.active_blocks(dow, minute, abs_day):
                if b.index == key[1] and bd == key[2] and b.task == key[3]:
                    return True
        return False

    def _can_carry(self, st, scheds, sim=None):
        sch = None
        for s in scheds:
            if s.id == st.key[0]:
                sch = s
                break
        if sch is None or not sch.enabled:
            return False
        blk = sch.block_by_index(st.key[1])
        if blk is None or not sch.block_carry_over(blk):
            return False
        # Forced ('require') carry-over means "don't interrupt an ongoing forced activity at block end":
        # ONLY continue if ALREADY running when the window ends (NEVER carry over queued/waiting or start new outside window!)
        if st.mode == 'require':
            return st.status == 'running'
        # Autonomous ('suggest') carry-over: if the Sim missed a need-based activity (sleep/shower/eat)
        # and their Energy/Hygiene/Hunger is already >= 80%, skip carrying it over!
        if sim is not None and st.task in ('sleep', 'shower', 'eat') and st.status not in ('running', 'queued'):
            pct = game.need_percent(sim, st.task)
            if pct is not None and pct >= NEED_FULL:
                return False
        if sim is not None and st.task == 'recreation' and st.status not in ('running', 'queued'):
            pct = activities.fun_percent(sim)
            if pct is not None and pct >= NEED_FULL:
                return False
        return True

    def _drop_carry(self, sid, key):
        try:
            idx = key[1][1]
        except Exception:
            return
        lst = self._carry.get(sid)
        if not lst:
            return
        keep = [ce for ce in lst
                if not (ce[0] == key[0] and ce[1] == idx and ce[2] == key[2] and ce[3] == key[3]
                        and ce[5] == key[4])]
        if keep:
            self._carry[sid] = keep
        else:
            del self._carry[sid]

    def _drop_carry_task(self, sid, sched_id, task):
        lst = self._carry.get(sid)
        if not lst:
            return
        keep = [ce for ce in lst if not (ce[0] == sched_id and ce[3] == task)]
        if keep:
            self._carry[sid] = keep
        else:
            del self._carry[sid]

    def _remember_carry(self, sim, st):
        sch = self._sched_by_id.get(st.key[0])
        if sch is None:
            return
        entry = (sch.id, st.key[1], st.key[2], st.key[3], sch.name, st.mode)
        lst = self._carry.setdefault(sim.sim_id, [])
        if entry not in lst:
            lst.append(entry)
            log.info('carry over {} for {} ({})'.format(st.key[3], game.sim_name(sim.sim_info), sch.name))

    def _push(self, sim, aff, target):
        ok = game.push(sim, aff, target)
        if ok:
            try:
                for si, _r in game.sim_interactions(sim):
                    if getattr(si, 'affordance', None) is aff:
                        self._mark_pushed(si)
            except Exception:
                pass
        return ok

    def _player_others(self, sim, st):
        out = []
        for si in self._other_sis(sim, st):
            try:
                if self._is_pushed(si):
                    continue
                aff = getattr(si, 'affordance', None)
                if game.is_user_directed(si):
                    if aff is not None and (getattr(si, 'crafting_process', None) is not None or classify.is_manual_cook_trigger(aff)):
                        self.note_player_cook(sim.sim_id)
                    out.append(si)
                elif not game.is_autonomous(si) and aff is not None:
                    # Preserve multi-phase manual cooking continuations (e.g. counter/stove/oven steps pushed with SOURCE_SCRIPT)
                    # so forced schedule blocks never cancel a meal the player explicitly ordered the Sim to cook!
                    if (getattr(si, 'crafting_process', None) is not None
                            or (self.player_cook_recent(sim.sim_id, window=45) and classify.is_cooking_continuation(aff))):
                        self.note_player_cook(sim.sim_id)
                        out.append(si)
            except Exception:
                pass
        return out

    def _on_toilet(self, sim):
        for si, _r in list(game.sim_interactions(sim)):
            try:
                if classify.is_toilet_interaction(game.affordance_name(getattr(si, 'affordance', None))):
                    return True
                tgt = getattr(si, 'target', None)
                if tgt is None or getattr(tgt, 'is_sim', False):
                    continue
                owner = getattr(tgt, 'part_owner', None) or tgt
                name = '{} {}'.format(type(owner).__name__,
                                      getattr(getattr(owner, 'definition', None), 'name', '') or '').lower()
                if 'toilet' in name:
                    return True
            except Exception:
                pass
        return False

    def _toilet_others(self, others):
        out = []
        for si in others:
            try:
                if classify.is_toilet_interaction(game.affordance_name(getattr(si, 'affordance', None))):
                    out.append(si)
            except Exception:
                pass
        return out

    def _block_others(self, sim, st):
        others = self._other_sis(sim, st)
        if not others:
            return False
        if self._player_others(sim, st):
            st.status = 'waiting'
            st.note = 'following your order'
            return True
        if self._toilet_others(others):
            # Let Sim finish using the toilet instead of fighting in a cancel loop; forced task resumes immediately after!
            st.status = 'waiting'
            st.note = 'using toilet'
            return True
        if st.mode == 'suggest':
            st.status = 'waiting'
            st.note = 'finishing what they are doing'
            return True
        for si in others:
            game.cancel(si, 'SimSchedules: required ' + st.task)
        return False

    def _is_eating(self, sim):
        try:
            for si, _r in list(game.sim_interactions(sim)):
                name = game.affordance_name(getattr(si, 'affordance', None))
                if self.classifier.matches(name, 'eat'):
                    return True
        except Exception:
            pass
        return False

    def _is_grab_serving_name(self, name):
        low = (name or '').lower()
        return any(h in low for h in _GRAB_SERVING_HINTS)

    def _is_valid_eat_aff(self, sim, aff, allow_quick):
        name = game.affordance_name(aff)
        if not name or classify.is_noise_interaction(name) or classify.is_picker_affordance(aff):
            return None
        low = name.lower()
        # NEVER push interactions that merely stash food into inventory / bag / pack
        if any(bad in low for bad in ('inventory', 'put_away', 'putaway', 'pack', 'sacklunch', 'cleanup', 'clean_up', 'throw_away', 'serve')):
            return None
        is_tod = game.is_toddler(sim.sim_info)
        tod_aff = classify.is_toddler_only_name(name)
        if tod_aff and not is_tod:
            return None
        if not allow_quick:
            if (classify.is_quick_meal(aff, name) or classify.is_food_recipe(aff)
                    or classify.is_cook_prep_name(name) or self.classifier.matches(name, 'quick')
                    or self.classifier.matches(name, 'cook')):
                return None
        r = self.classifier.rank(name, 'eat')
        if r is not None:
            return r
        if allow_quick and (classify.is_quick_meal(aff, name) or self.classifier.matches(name, 'quick')):
            return 100
        return None

    def _food_objects(self):
        """[(obj, is fridge, [affordances])] of the lot objects that may offer something to eat, looked up once per
        tick for all Sims. Going through every affordance of every object takes long on a full lot, and a hungry Sim
        with no food around asks every sim minute: objects with nothing to eat are remembered by id. Food, dishes
        being made and fridges are always looked at, and so is anything new."""
        cached = self._tick_cache.get('food_objects')
        if cached is not None:
            return cached
        out = []
        no_food = {}
        for obj in game.lot_objects():
            oid = getattr(obj, 'id', None)
            always = (oid is None or getattr(obj, 'crafting_component', None) is not None
                      or getattr(obj, 'consumable_component', None) is not None)
            if not always:
                until = self._no_food.get(oid)
                if until is not None and self._tick_no < until:
                    no_food[oid] = until
                    continue
            is_fr = game.is_fridge(obj)
            affs = [aff for aff in game.object_affordances(obj, None) if self._may_be_eating(aff)]
            if affs or is_fr:
                out.append((obj, is_fr, affs))
            elif not always:
                # spread out, so they are not all looked at again in the same minute
                no_food[oid] = self._tick_no + NO_FOOD_RECHECK_TICKS + oid % NO_FOOD_RECHECK_TICKS
        self._no_food = no_food
        self._tick_cache['food_objects'] = out
        return out

    def _may_be_eating(self, aff):
        """Could this be an eat interaction for any Sim, quick meals included? The answer never changes for a class."""
        known = self._eat_affs.get(aff)
        if known is None:
            name = game.affordance_name(aff)
            known = bool(name) and (self.classifier.rank(name, 'eat') is not None or classify.is_quick_meal(aff, name)
                                    or self.classifier.matches(name, 'quick'))
            self._eat_affs[aff] = known
        return known

    def _eat_candidates(self, sim, allow_quick):
        """Build a clean, prioritized list of (tier, spoiled_pen, rank, dist, obj, aff, single_plate):
          Tier 0: Prepared food in Sim's own inventory
          Tier 1: Prepared food on lot (single plates & multi-serving platters — NOT skipping in_use platters!)
          Tier 2: Fridge leftovers (fridge_GrabLeftovers + food inside fridge inventory)
          Tier 3: Quick meals (ONLY when allow_quick is True!)
        """
        cands = []
        seen = set()

        def add_cand(tier, obj, aff, r, single_plate):
            key = (getattr(obj, 'id', id(obj)), aff)
            if key in seen:
                return
            seen.add(key)
            spoil = 1 if game.is_spoiled(obj) else 0
            cands.append((tier, spoil, r, game.distance(sim, obj), obj, aff, single_plate))

        # Tier -1: Food ALREADY held in the Sim's own hand (eat it directly, NEVER grab another leftover!)
        for obj in game.carried_objects(sim):
            for aff in game.object_affordances(obj, None):
                r = self._is_valid_eat_aff(sim, aff, allow_quick=False)
                if r is not None:
                    add_cand(-1, obj, aff, r, single_plate=False)

        # Tier 0: Sim's own inventory
        for obj in game.inventory_objects(sim):
            for aff in game.object_affordances(obj, None):
                r = self._is_valid_eat_aff(sim, aff, allow_quick=False)
                if r is not None:
                    add_cand(0, obj, aff, r, single_plate=False)

        # Tier 1 & Tier 2 & Tier 3: Lot objects
        fridges = []
        for obj, is_fr, affs in self._food_objects():
            if is_fr:
                fridges.append(obj)
            for aff in affs:
                name = game.affordance_name(aff)
                r = self._is_valid_eat_aff(sim, aff, allow_quick=allow_quick)
                if r is None:
                    continue
                if classify.is_leftovers_name(name):
                    # Fridge leftovers (Tier 2, multi-Sim friendly — ALWAYS beat raw fridge-inventory single plates!)
                    add_cand(2, obj, aff, 0, single_plate=False)
                elif r >= 100:
                    # Quick meal (Tier 3, only reachable when allow_quick=True)
                    add_cand(3, obj, aff, r, single_plate=False)
                elif is_fr:
                    # Other non-leftover fridge eat interactions
                    add_cand(2, obj, aff, r + 15, single_plate=False)
                else:
                    # Prepared food on counters/tables/etc.
                    # Multi-serving grab interactions are NEVER skipped just because another Sim is grabbing too.
                    is_multi = self._is_grab_serving_name(name)
                    add_cand(1, obj, aff, r, single_plate=not is_multi)

        # Also check prepared food items stored inside fridge inventories (Tier 2 fallback, BELOW fridge_GrabLeftovers!)
        for fr in fridges:
            for item in game.object_inventory(fr):
                for aff in game.object_affordances(item, None):
                    r = self._is_valid_eat_aff(sim, aff, allow_quick=False)
                    if r is not None:
                        is_multi = self._is_grab_serving_name(game.affordance_name(aff))
                        add_cand(2, item, aff, r + 25, single_plate=not is_multi)

        cands.sort(key=lambda x: (x[0], x[1], x[2], x[3]))
        return cands

    def _start_eat(self, sim, st, give_up):
        allow_quick = self.quick_meals_allowed(sim)
        # Periodically clear failed_cands so newly routable food / leftovers can be retried
        if self._tick_no - st.failed_clear_tick >= 15:
            st.failed_cands.clear()
            st.failed_clear_tick = self._tick_no

        cands = self._eat_candidates(sim, allow_quick)
        if not cands:
            st.status = 'waiting'
            st.note = 'no prepared food or leftovers' if not allow_quick else 'no food on lot'
            return False

        # Avoid pushing two Sims onto the exact same single-serving plate while the first Sim is walking to it
        claimed_plates = {
            other_st.target_id
            for other_sid, other_st in self.states.items()
            if other_sid != sim.sim_id and other_st.task == 'eat'
            and other_st.status in ('queued', 'running') and other_st.target_id is not None
        }

        tries = 0
        busy_only = False
        for tier, spoil, _r, _dist, obj, aff, single_plate in cands:
            if single_plate and (game.in_use(obj) or getattr(obj, 'id', None) in claimed_plates):
                busy_only = True
                continue
            cand_key = (getattr(obj, 'id', id(obj)), aff)
            if cand_key in st.failed_cands:
                continue
            if tries >= MAX_EAT_SCAN_PER_TICK:
                break
            tries += 1
            if self._push(sim, aff, obj):
                st.status = 'queued'
                st.note = ''
                st.target_id = getattr(obj, 'id', None)
                st.last_cand_key = cand_key
                st.extra_affs.add(aff)
                st.attempts = 0
                aff_nm = game.affordance_name(aff)
                if tier >= 1 and (classify.is_leftovers_name(aff_nm) or self._is_grab_serving_name(aff_nm)):
                    st.grab_count = getattr(st, 'grab_count', 0) + 1
                    self.note_eat_grab(sim.sim_id)
                log.info('pushed eat: {} (tier {}) for {}'.format(
                    aff_nm, tier, game.sim_name(sim.sim_info)))
                return True
            st.failed_cands.add(cand_key)

        if tries == 0 and busy_only:
            st.status, st.note = 'waiting', 'waiting for food'
            return False

        # All candidates failed (e.g. fridge has no leftovers right now and no plate on counter).
        # Keep waiting gently rather than permanently giving up when no prepared food exists!
        if not allow_quick:
            st.status = 'waiting'
            st.note = 'waiting for prepared food or leftovers'
            return False

        st.attempts += 1
        st.status, st.note = 'pending', 'the game refused every option it tried'
        if st.attempts >= give_up:
            st.status = 'gave_up'
            log.info('gave up on eat for {}'.format(game.sim_name(sim.sim_info)))
        return False

    def _push_eat_candidate(self, sim):
        allow_quick = self.quick_meals_allowed(sim)
        cands = self._eat_candidates(sim, allow_quick)
        tries = 0
        for _tier, _spoil, _r, _dist, obj, aff, single_plate in cands:
            if single_plate and game.in_use(obj):
                continue
            if tries >= MAX_EAT_SCAN_PER_TICK:
                break
            tries += 1
            if self._push(sim, aff, obj):
                self.note_eat_grab(sim.sim_id)
                return True
        return False

    def _urgent_need(self, sim, task):
        """The need this Sim must see to before starting the task, or None: the bladder first, then whichever is lowest."""
        if game.is_infant(sim.sim_info):
            return None
        bladder = game.motive_percent(sim.sim_info, 'motive_Bladder')
        if bladder is not None and bladder < BLADDER_URGENT:
            return 'bladder'
        if game.is_toddler(sim.sim_info):
            return None
        low = []
        for need in ('eat',) if task == 'work' else ('eat', 'sleep', 'shower'):
            pct = game.need_percent(sim, need)
            if pct is not None and pct < NEED_URGENT:
                low.append((pct, need != task, need))
        need = min(low)[2] if low else None
        return None if need == task else need

    def _seeing_to(self, sim, need):
        if need == 'bladder':
            return self._on_toilet(sim)
        if need == 'eat' and self.eat_grab_recent(sim.sim_id):
            return True
        return any(self.classifier.matches(game.affordance_name(getattr(si, 'affordance', None)), need)
                   for si, _r in list(game.sim_interactions(sim)))

    def _push_need(self, sim, need):
        if need == 'bladder':
            return self._push_toilet(sim)
        if need == 'eat':
            return self._push_eat_candidate(sim)
        if need == 'sleep':
            for _tier, _ap, _rank, _dist, tgt, obj, aff in self._sleep_candidates(sim)[:MAX_PUSH_TRIES_PER_TICK]:
                if self._push(sim, aff, tgt) or (tgt is not obj and self._push(sim, aff, obj)):
                    return True
            return False
        options = self._shower_options(sim)
        free = [(obj, aff) for oid, (obj, aff) in options.items()
                if not game.in_use(obj) and self.showers.held_for(oid) in (None, sim.sim_id)
                and not self._shower_room_busy(obj, options, sim.sim_id)]
        free.sort(key=lambda c: game.distance(sim, c[0]))
        return any(self._push(sim, aff, obj) for obj, aff in free[:MAX_PUSH_TRIES_PER_TICK])

    def _tend_first(self, sim, st):
        """Before a task starts (catching up on a missed one included): a need that is more pressing goes first.
        Returns True while the task has to wait. When nothing can be done about the need, the task goes ahead."""
        if self._is_carry_key(st.key) and st.mode == 'require':
            return False
        if st.status == 'queued' or (st.status == 'running' and st.task != 'sleep'):
            return False
        if st.cooked or st.helper_id is not None or self._tick_no < st.grab_wait_until \
                or self._is_helper_for_other(sim.sim_id):
            return False
        own = game.need_percent(sim, st.task)
        if own is not None and own >= (NEED_FULL if st.mode == 'suggest' else NEED_MAX):
            return False
        need = self._urgent_need(sim, st.task)
        # Once they are seeing to it, let them finish, except sleeping on while this task's own need got pressing
        if st.tending is not None and need in (None, st.tending) and self._seeing_to(sim, st.tending) \
                and not (st.tending == 'sleep' and need is None and own is not None and own < NEED_URGENT):
            st.status, st.note = 'waiting', TEND_NOTES[st.tending]
            return True
        if need != st.tending:
            st.tending, st.tend_tries, st.tend_since = need, 0, self._tick_no
        if need is None:
            return False
        others = self._other_sis(sim, st)
        if others and self._player_others(sim, st):
            return False
        if self._seeing_to(sim, need):
            if need == 'bladder':
                self.note_toilet_trip(sim.sim_id)
            st.status, st.note = 'waiting', TEND_NOTES[need]
            return True
        if st.tend_tries >= TEND_TRIES or self._tick_no - st.tend_since > TEND_WAIT_TICKS:
            return False
        if others and st.mode == 'suggest':
            st.status, st.note = 'waiting', 'finishing what they are doing'
            return True
        if need == 'eat':
            if getattr(self, '_eat_budget', 0) <= 0:
                st.status, st.note = 'waiting', 'waiting for a turn to eat'
                return True
            self._eat_budget -= 1
        if need == 'bladder':
            self.note_toilet_trip(sim.sim_id)
        if self._push_need(sim, need):
            for si in others:
                game.cancel(si, 'SimSchedules: urgent need first')
            st.tend_tries += 1
            st.status, st.note = 'waiting', TEND_NOTES[need]
            log.info('{} first for {} (before {})'.format(need, game.sim_name(sim.sim_info), st.task))
            return True
        if need == 'bladder':
            st.status, st.note = 'waiting', 'waiting for toilet'
            return True
        st.tend_tries += 1
        return False

    def _maybe_sleep_hunger_running(self, sim, st, running):
        bladder = game.motive_percent(sim.sim_info, 'motive_Bladder')
        if bladder is not None and bladder < BLADDER_URGENT:
            return      # they are about to get up for the toilet: food comes after that
        hunger = game.motive_percent(sim.sim_info, 'motive_Hunger')
        if hunger is None or hunger >= NEED_LOW or self.eat_grab_recent(sim.sim_id):
            return
        if self._push_eat_candidate(sim):
            for si in list(running):
                game.cancel(si, 'SimSchedules: waking up because of hunger')
            st.status = 'pending'
            st.note = 'waking up to eat'
            log.info('{} got up to eat during sleep'.format(game.sim_name(sim.sim_info)))

    def _maybe_sleep_hunger_idle(self, sim, st):
        if self._is_eating(sim):
            st.status, st.note = 'waiting', 'eating because hungry'
            return True
        hunger = game.motive_percent(sim.sim_info, 'motive_Hunger')
        if hunger is not None and hunger < NEED_LOW:
            if self.eat_grab_recent(sim.sim_id):
                # Just grabbed food: give them time to eat it instead of grabbing another plate.
                st.status, st.note = 'waiting', 'going to eat because hungry'
                return True
            if self._push_eat_candidate(sim):
                st.status, st.note = 'waiting', 'going to eat because hungry'
                return True
        return False

    def _is_helper_for_other(self, sim_id):
        for sid, st in self.states.items():
            if sid == sim_id:
                continue
            if st.helper_id == sim_id and st.status not in ('done', 'skipped', 'cancelled', 'gave_up'):
                return True
        return False

    def _handle_sleep_idle(self, sim, st, was_active):
        if self._is_carry_key(st.key):
            # Forced sleep carry-over NEVER restarts sleep once woken up.
            # Suggest sleep carry-over: if they already slept (even if they woke for toilet before window ended), mark done;
            # if Energy >= 80%, skip (don't push sleep when not tired!).
            if st.mode == 'require' or was_active or getattr(st, 'has_slept', False):
                st.status, st.note = 'done', 'woke up after sleep block'
                return
            pct = game.need_percent(sim, 'sleep')
            if pct is not None and pct >= NEED_FULL:
                st.status, st.note = 'skipped', 'not tired'
                return
        # If a queued sleep interaction dropped BEFORE ever running (e.g. blocked bed side or invalid part),
        # remember that candidate as failed so we immediately try a different bed/part/sofa instead of looping!
        if was_active and st.status == 'queued' and st.last_cand_key is not None:
            st.failed_cands.add(st.last_cand_key)
            st.last_cand_key = None
        if st.status in ('running', 'queued'):
            st.status = 'pending'
        # The target of the last push is forgotten, but the bed they OWN (st.bed_id) is kept for the whole block,
        # so a Sim who gets up for the toilet or food goes back to the same bed and nobody else takes it.
        st.target_id = None
        st.target_part_id = None
        if self._is_helper_for_other(sim.sim_id):
            st.status, st.note = 'waiting', 'putting a toddler to bed'
            return
        pct = game.need_percent(sim, 'sleep')
        if pct is not None and pct >= (NEED_FULL if st.mode == 'suggest' else NEED_MAX):
            st.status, st.note = 'skipped', 'not tired'
            return
        others = self._other_sis(sim, st)
        if others:
            if self._player_others(sim, st):
                st.status, st.note = 'waiting', 'following your order'
                return
            if self._toilet_others(others):
                self.note_toilet_trip(sim.sim_id)
                st.status, st.note = 'waiting', 'using toilet'
                return
            if st.mode == 'suggest' and not st.bed_blocked:
                st.status, st.note = 'waiting', 'finishing what they are doing'
                return
            game.cancel_others(sim, [], 'SimSchedules: time to sleep')
        # Woken up by a need (the bladder most of all): see to it instead of going straight back to bed.
        if self._tend_first(sim, st):
            return
        self.clear_toilet_trip(sim.sim_id)
        if game.is_toddler(sim.sim_info):
            if was_active:
                st.status, st.note = 'done', 'put to bed'
                return
            return self._start_toddler_sleep(sim, st)
        self._start_sleep(sim, st)

    def _is_valid_sleep_aff(self, sim, aff, obj=None):
        name = game.affordance_name(aff)
        if not name or classify.is_noise_interaction(name) or classify.is_picker_affordance(aff):
            return None
        if classify.is_sleep_internal(name):
            return None
        low = name.lower()
        # Filter out infant cribs, bassinets, pet beds, NPC-only / occult / dumpster sleep interactions!
        if any(bad in low for bad in (
            'crib', 'bassinet', 'cradle', 'infant', 'petbed', 'pet_bed',
            'butler', 'dumpster', 'hotsprings', 'fairyhome', 'mermaid', 'vampire_hibernate', 'coffin',
        )):
            return None
        is_tod = game.is_toddler(sim.sim_info)
        is_ch = game.is_child(sim.sim_info)
        if obj is not None:
            obj_nm = (getattr(getattr(obj, 'definition', None), 'name', '') or '').lower()
            if any(bad in obj_nm for bad in ('crib', 'bassinet', 'cradle', 'infant', 'petbed', 'pet_bed')):
                return None
            if 'toddler' in obj_nm and not is_tod:
                return None
        if classify.is_toddler_only_name(name) and not is_tod:
            return None
        toks = set(classify.tokens(name))
        if 'child' in toks and not is_ch:
            return None
        r = self.classifier.rank(name, 'sleep')
        if r is None:
            return None
        return r

    def _sleep_candidates(self, sim):
        """Prioritized free sleep targets:
        - Tier 0: Completely unoccupied & unclaimed bed (sleep, pushed on bed obj itself so Sims 4 picks best side)
        - Tier 1: Occupied/claimed double bed shared ONLY with romantic partner/spouse
        - Tier 2: Unoccupied bed nap
        - Tier 3: Sofa / chair / tent fallback when no free bed is available
        - Tier 4: Bathtub fallback"""
        prefer_bed = bool(config.settings().get('sleep_in_bed', False))
        # Track beds currently claimed by other Sims who are already walking to / sleeping in them
        claimed = {}
        for other_sid, other_st in self.states.items():
            if other_sid == sim.sim_id:
                continue
            if other_st.task == 'sleep' and other_st.status in ('queued', 'running') and other_st.target_id is not None:
                claimed.setdefault(other_st.target_id, []).append((other_sid, other_st.target_part_id))
        # A bed owned by a Sim who is only temporarily out of it (toilet, food, ...) stays theirs until they are
        # definitely done sleeping; only a partner who may share it can use the other side.
        for bed_id, (owner_sid, part_id) in self._bed_owners(exclude_sid=sim.sim_id).items():
            lst = claimed.setdefault(bed_id, [])
            if all(c[0] != owner_sid for c in lst):
                lst.append((owner_sid, part_id))

        cands = []
        seen = set()
        for whole in game.lot_objects():
            affs = list(game.object_affordances(whole, None))
            for obj in beds.bed_units(whole):
                oid = getattr(obj, 'id', None)
                claimers = claimed.get(oid, [])
                for aff in affs:
                    r = self._is_valid_sleep_aff(sim, aff, obj=whole)
                    if r is None:
                        continue
                    if obj is not whole and not game.part_supports_affordance(obj, aff):
                        continue
                    free_targets, is_shared = game.free_bed_targets(obj, sim=sim, aff=aff)
                    if not free_targets:
                        continue
                    # If another Sim is already walking to this unoccupied bed, check if we can share it (adult spouses/partners ONLY!)
                    if claimers and not is_shared:
                        parts = getattr(obj, 'parts', None) or ()
                        sleep_parts = [p for p in parts if not game.in_use(p) and game.part_supports_affordance(p, aff)]
                        claimed_parts = {cp for _csid, cp in claimers if cp is not None}
                        all_allowed = True
                        for csid, _cp in claimers:
                            other_sim = self._sim_by_id(csid)
                            if other_sim is None or not game.can_share_bed(sim, other_sim):
                                all_allowed = False
                                break
                        if all_allowed and len(sleep_parts) >= 2:
                            avail = [p for p in sleep_parts if getattr(p, 'id', id(p)) not in claimed_parts]
                            if not avail:
                                continue
                            free_targets = avail
                            is_shared = True
                        else:
                            # Single bed or disallowed pair (e.g. opposite-sex minors / siblings / non-partners) -> skip!
                            continue

                    name = game.affordance_name(aff)
                    is_bed = classify.is_bed_sleep_name(name)
                    if is_shared and not is_bed:
                        continue
                    low = name.lower()
                    is_nap = 'nap' in low and 'sleep' not in low
                    if is_bed:
                        if not is_shared and not is_nap:
                            tier = 0
                        elif is_shared and not is_nap:
                            tier = 1
                        else:
                            tier = 2
                    elif 'bathtub' in low:
                        tier = 4 if prefer_bed else 3
                    else:
                        tier = 3
                    auto_pen = 1 if ('autonomous' in low or 'generic_bed_sleep' in low) else 0
                    dist = game.distance(sim, obj)
                    for tgt in free_targets:
                        key = (getattr(tgt, 'id', id(tgt)), aff)
                        if key in seen:
                            continue
                        seen.add(key)
                        cands.append((tier, auto_pen, r, dist, tgt, obj, aff))
        cands.sort(key=lambda c: (c[0], c[1], c[2], c[3]))
        return cands

    def _start_sleep(self, sim, st):
        if self._tick_no - st.failed_clear_tick >= 30:
            st.failed_cands.clear()
            st.failed_clear_tick = self._tick_no

        cands = self._sleep_candidates(sim)
        if st.bed_id is not None:
            own = [c for c in cands if getattr(c[5], 'id', None) == st.bed_id]
            if st.bed_wait >= OWN_BED_PATIENCE or not self._bed_exists(st.bed_id):
                log.info('{} gave up their bed (not available)'.format(game.sim_name(sim.sim_info)))
                st.bed_id = None
                st.bed_part_id = None
                st.bed_wait = 0
            elif own:
                cands = own
            else:
                # Their own bed is taken right now: wait for it instead of switching beds.
                st.bed_wait += 1
                st.status, st.note, st.bed_blocked = 'waiting', 'waiting for own bed', True
                return
        if not cands:
            st.status, st.note, st.bed_blocked = 'waiting', 'all beds are occupied', True
            return
        # If every candidate has failed once, clear failed_cands once so we can retry fresh
        avail = [c for c in cands if (getattr(c[4], 'id', id(c[4])), c[6]) not in st.failed_cands]
        if not avail and st.failed_cands:
            st.failed_cands.clear()
            st.failed_clear_tick = self._tick_no
            avail = cands
        tries = 0
        for tier, _ap, _rank, _dist, tgt, obj, aff in avail:
            cand_key = (getattr(tgt, 'id', id(tgt)), aff)
            if tries >= MAX_EAT_SCAN_PER_TICK:
                break
            tries += 1
            if self._push(sim, aff, tgt) or (tgt is not obj and self._push(sim, aff, obj)):
                st.status, st.note, st.bed_blocked = 'queued', '', False
                st.target_id = getattr(obj, 'id', None)
                st.target_part_id = getattr(tgt, 'id', None) if tgt is not obj else None
                st.bed_wait = 0
                st.last_cand_key = cand_key
                st.extra_affs.add(aff)
                st.attempts = 0
                obj_nm = getattr(getattr(obj, 'definition', None), 'name', '') or type(obj).__name__
                log.info('pushed sleep: {} on {}#{} (tier {}) for {}'.format(
                    game.affordance_name(aff), obj_nm, getattr(obj, 'id', '?'), tier, game.sim_name(sim.sim_info)))
                return
            st.failed_cands.add(cand_key)
        st.attempts += 1
        if st.bed_id is not None:
            # The game refused their own bed: count it towards giving the bed up.
            st.bed_wait += 10
        st.status, st.note, st.bed_blocked = 'pending', 'the game refused the bed', True

    def _remember_bed(self, st, si):
        """Record the bed a Sim actually fell asleep in as theirs for this block (sofas etc. are never owned)."""
        try:
            tgt = getattr(si, 'target', None)
            if tgt is None or getattr(tgt, 'is_sim', False):
                return
            owner = getattr(tgt, 'part_owner', None) or tgt
            obj_nm = (getattr(getattr(owner, 'definition', None), 'name', '') or '').lower()
            aff_nm = game.affordance_name(getattr(si, 'affordance', None))
            if 'bed' not in obj_nm and not classify.is_bed_sleep_name(aff_nm):
                return
            unit = beds.bed_unit(tgt)
            bid = getattr(unit, 'id', None)
            if bid is None:
                return
            st.bed_id = bid
            st.bed_part_id = getattr(tgt, 'id', None) if tgt is not owner and tgt is not unit else None
            st.bed_wait = 0
        except Exception:
            pass

    def _bed_owners(self, exclude_sid=None):
        """bed id -> (owner sim id, part id) for every Sim still inside their sleep block."""
        out = {}
        for sid, st in self.states.items():
            if sid == exclude_sid or st.task != 'sleep' or st.bed_id is None:
                continue
            if st.status in ('done', 'skipped', 'cancelled', 'gave_up'):
                continue
            if self._sim_by_id(sid) is None:
                continue
            out[st.bed_id] = (sid, st.bed_part_id)
        return out

    def bed_owner(self, bed_id):
        """Sim id that owns this bed for their current sleep block, or None."""
        if bed_id is None:
            return None
        owner = self._bed_owners().get(bed_id)
        return owner[0] if owner else None

    def _bed_exists(self, bed_id):
        return beds.unit_exists(bed_id)

    def _pick_helper(self, toddler, for_sleep=False, allow_wake_required=False):
        info = getattr(toddler, 'sim_info', None)
        if info is None:
            return None
        best = None
        best_score = None
        for s in game.instanced_sims():
            if s.sim_id == toddler.sim_id:
                continue
            si = getattr(s, 'sim_info', None)
            if si is None or getattr(si, 'household_id', None) != getattr(info, 'household_id', None):
                continue
            if not game.is_teen_or_older(si):
                continue
            st_h = self.states.get(s.sim_id)
            asleep = False
            required_busy = False
            if for_sleep:
                try:
                    for si2, r2 in game.sim_interactions(s):
                        if r2 and self.classifier.matches(
                                game.affordance_name(getattr(si2, 'affordance', None)), 'sleep'):
                            asleep = True
                            break
                except Exception:
                    pass
                if asleep:
                    continue
            if st_h is not None and st_h.status not in ('done', 'skipped', 'cancelled', 'gave_up'):
                if st_h.task == 'sleep':
                    if for_sleep:
                        if st_h.status == 'running':
                            continue
                        if st_h.mode == 'require':
                            required_busy = True
                    else:
                        if st_h.mode == 'require' and not allow_wake_required:
                            continue
                        asleep = True
                elif st_h.mode == 'require':
                    required_busy = True
            busy = False
            try:
                busy = any(True for _ in game.sim_interactions(s))
            except Exception:
                pass
            cg_prio = game.caregiver_priority(s, toddler)
            score = (cg_prio, 1 if required_busy else 0, 1 if asleep else 0, 1 if busy and not asleep else 0,
                     game.distance(toddler, s))
            if best_score is None or score < best_score:
                best, best_score = s, score
        return best

    def _handle_toddler_shower(self, sim, st, running, queued, give_up):
        if running:
            st.status, st.note = 'running', 'being cleaned'
            st.si = running[0]
            return
        if queued:
            st.status, st.note = 'queued', 'cleaning is on the way'
            return
        if st.status == 'running':
            pct = game.need_percent(sim, 'shower')
            last = (getattr(st, 'toddler_last_name', '') or '').lower()
            last_is_bath = ('bath' in last) or ('bathe' in last)
            if ((not last_is_bath) and (not getattr(st, 'toddler_bath_done', False))
                    and pct is not None and pct < NEED_FULL):
                st.toddler_bath_stage = True
                st.attempts = 0
                st.status = 'pending'
                st.note = 'still dirty; needs a bath'
                log.info('toddler {} clean {:.0f}% after diaper change; giving a bath'.format(
                    game.sim_name(sim.sim_info), pct * 100.0))
            else:
                st.status, st.note = 'done', ''
                return
        if st.status == 'queued':
            st.attempts += 1
            st.status = 'pending'
        pct = game.need_percent(sim, 'shower')
        if pct is not None and pct >= (NEED_FULL if st.mode == 'suggest' else NEED_MAX):
            st.status, st.note = 'skipped', 'not dirty'
            return
        if st.attempts >= give_up:
            st.status = 'gave_up'
            log.info('gave up on cleaning toddler {}'.format(game.sim_name(sim.sim_info)))
            return
        helper = self._pick_helper(sim)
        if helper is None:
            st.status, st.note = 'waiting', 'no one available to clean the toddler'
            return
        res = work.find_special_affordances('clean_toddler', helper, sim)
        if getattr(st, 'toddler_bath_stage', False):
            bath_all = [r for r in res if ('bath' in (game.affordance_name(r[0]) or '').lower())]
            if not bath_all:
                st.attempts += 1
                st.status, st.note = 'waiting', 'no way to clean the toddler'
                return
            free = []
            for r in bath_all:
                tgt = r[1]
                busy = False
                try:
                    if tgt is not sim and hasattr(tgt, 'id'):
                        busy = bool(game.in_use(tgt))
                except Exception:
                    busy = False
                if not busy:
                    free.append(r)
            if not free:
                st.status, st.note = 'waiting', 'waiting for a shower to be free'
                return
            res = free
        if not res:
            st.attempts += 1
            st.status, st.note = 'waiting', 'no way to clean the toddler'
            return
        for aff, target, _prio in res[:5]:
            if self._push(helper, aff, target):
                st.helper_id = helper.sim_id
                st.extra_affs.add(aff)
                st.toddler_last_name = game.affordance_name(aff)
                if getattr(st, 'toddler_bath_stage', False):
                    st.toddler_bath_done = True
                    st.toddler_bath_stage = False
                st.status = 'queued'
                st.note = '{} is cleaning the toddler'.format(game.sim_name(helper.sim_info))
                return
        st.attempts += 1
        st.status, st.note = 'waiting', 'no way to clean the toddler'

    def _start_toddler_sleep(self, sim, st):
        helper = self._pick_helper(sim, for_sleep=True)
        if helper is None:
            st.status, st.note = 'waiting', 'no adult available to put the toddler to bed'
            return
        res = work.find_special_affordances('put_to_bed', helper, sim)
        if not res:
            st.status, st.note = 'waiting', 'no put-to-bed interaction found'
            return
        for aff, target, _prio in res[:3]:
            if self._push(helper, aff, target):
                st.status = 'queued'
                st.extra_affs.add(aff)
                st.helper_id = helper.sim_id
                st.target_id = getattr(target, 'id', None)
                st.note = '{} is putting them to bed'.format(game.sim_name(helper.sim_info))
                return
        st.attempts += 1
        st.status, st.note = 'waiting', 'waiting for an adult to put them to bed'

    def _hungry_toddlers(self, sim):
        """Return household infants & toddlers with critical Hunger < 15% (regardless of whether they are in a schedule)."""
        out = []
        try:
            hh = sim.sim_info.household_id
        except Exception:
            return out
        for s in game.instanced_sims():
            if s.sim_id == sim.sim_id:
                continue
            info = getattr(s, 'sim_info', None)
            if info is None or info.household_id != hh:
                continue
            if not (game.is_infant(info) or game.is_toddler(info)):
                continue
            pct = game.motive_percent(info, 'motive_Hunger')
            if pct is not None and pct < BABY_HUNGER_CRITICAL:
                out.append((pct, s))
        out.sort(key=lambda t: t[0])
        return [s for _p, s in out]

    def _push_feed_toddler(self, helper, toddler, affs_out):
        res = work.find_special_affordances('feed', helper, toddler)
        if not res:
            return False
        for aff, target, _prio in res[:3]:
            if self._push(helper, aff, target):
                affs_out.add(aff)
                return True
        return False

    def _dispatch_emergency_baby_feed(self, work_list):
        """Whenever ANY household infant/toddler (scheduled or not) has Hunger < 15% during any
        active forced block or active sleep block (forced or suggested), assign ONE household Teen+
        Sim to feed them (prioritizing parents > relatives/caregivers > other household members)."""
        finished_status = ('done', 'skipped', 'cancelled', 'gave_up')
        active_hhs = set()
        for _, _sid, sim, st in work_list:
            if st.status in finished_status or self._is_carry_key(st.key):
                continue
            if st.mode == 'require' or st.task == 'sleep':
                try:
                    active_hhs.add(sim.sim_info.household_id)
                except Exception:
                    pass

        # Clean up finished or stale emergency feed assignments
        for baby_id in list(self._emergency_feed):
            entry = self._emergency_feed[baby_id]
            helper = self._sim_by_id(entry.get('helper_id'))
            affs = entry.get('affs') or set()
            still_feeding = False
            if helper is not None:
                try:
                    for si, _r in list(game.sim_interactions(helper)):
                        if getattr(si, 'affordance', None) in affs:
                            still_feeding = True
                            break
                except Exception:
                    pass
            if still_feeding:
                st_h = self.states.get(helper.sim_id)
                if st_h is not None and st_h.status not in finished_status:
                    st_h.note = 'feeding a hungry baby/toddler'
                continue
            # Not running/queued anymore: clear if baby is no longer < 15% hungry or helper gone
            baby = self._sim_by_id(baby_id)
            pct = game.motive_percent(baby.sim_info, 'motive_Hunger') if baby is not None else None
            if baby is None or pct is None or pct >= BABY_HUNGER_CRITICAL or entry.get('attempts', 0) >= 6:
                del self._emergency_feed[baby_id]
            else:
                entry['helper_id'] = None
                entry['affs'] = set()

        if not active_hhs:
            return

        # Scan all household infants & toddlers with critical Hunger < 15%
        babies = []
        for s in game.instanced_sims():
            info = getattr(s, 'sim_info', None)
            if info is None:
                continue
            try:
                if info.household_id not in active_hhs:
                    continue
            except Exception:
                continue
            if not (game.is_infant(info) or game.is_toddler(info)):
                continue
            pct = game.motive_percent(info, 'motive_Hunger')
            if pct is not None and pct < BABY_HUNGER_CRITICAL:
                babies.append((pct, s))
        babies.sort(key=lambda t: t[0])

        for _pct, baby in babies:
            try:
                from simkit_core import registry
                if registry.is_target_claimed(baby.sim_id, exclude_mod='schedules'):
                    continue
            except Exception:
                pass
            entry = self._emergency_feed.get(baby.sim_id)
            if entry is not None and entry.get('helper_id') is not None:
                continue
            attempts = entry.get('attempts', 0) if entry is not None else 0
            if attempts >= 6:
                continue
            helper = self._pick_helper(baby, for_sleep=False, allow_wake_required=True)
            if helper is None:
                continue
            affs = set()
            if self._push_feed_toddler(helper, baby, affs):
                # Wake sleeping helper immediately so they go feed the < 15% baby
                for si, _r in list(game.sim_interactions(helper)):
                    if self.classifier.matches(game.affordance_name(getattr(si, 'affordance', None)), 'sleep'):
                        game.cancel(si, 'SimSchedules: feeding a hungry baby/toddler')
                self._emergency_feed[baby.sim_id] = {
                    'helper_id': helper.sim_id,
                    'affs': affs,
                    'attempts': attempts,
                }
                st_h = self.states.get(helper.sim_id)
                if st_h is not None and st_h.status not in finished_status:
                    st_h.status = 'waiting'
                    st_h.note = 'feeding a hungry baby/toddler'
            else:
                self._emergency_feed[baby.sim_id] = {
                    'helper_id': None,
                    'affs': set(),
                    'attempts': attempts + 1,
                }

    def _handle_hungry_toddler_care(self, sim, st):
        if not game.is_teen_or_older(sim.sim_info):
            return False
        try:
            for si, _r in list(game.sim_interactions(sim)):
                if getattr(si, 'affordance', None) in st.feed_affs:
                    st.note = 'feeding a hungry baby/toddler'
                    return True
        except Exception:
            pass
        toddlers = self._hungry_toddlers(sim)
        if not toddlers:
            if st.feed_affs or st.feeding_id is not None:
                st.feed_affs = set()
                st.feeding_id = None
                st.feed_attempts = 0
            return False
        toddler = toddlers[0]
        if st.feeding_id != toddler.sim_id:
            helper = self._pick_helper(toddler, for_sleep=False, allow_wake_required=True)
            if helper is not sim:
                return False
            st.feeding_id = toddler.sim_id
            st.feed_attempts = 0
        if st.feed_attempts >= 6:
            st.feed_affs = set()
            st.feeding_id = None
            return False
        if self._push_feed_toddler(sim, toddler, st.feed_affs):
            for si, _r in list(game.sim_interactions(sim)):
                if self.classifier.matches(game.affordance_name(getattr(si, 'affordance', None)), 'sleep'):
                    game.cancel(si, 'SimSchedules: feeding a hungry baby/toddler')
            st.status = 'waiting'
            st.note = 'feeding a hungry baby/toddler'
            return True
        st.feed_attempts += 1
        return False

    def _homework_candidates(self, sim):
        """Find age-appropriate homework interactions (inventory first, then lot; regular homework before extra credit)."""
        is_ch = game.is_child(sim.sim_info)
        age = game.age_name(sim.sim_info)
        is_teen = (age == 'teen')
        cands = []
        seen = set()

        def consider(tier_base, obj):
            for aff in game.object_affordances(obj, None):
                if classify.is_picker_affordance(aff):
                    continue
                name = game.affordance_name(aff)
                r = self.classifier.rank(name, 'homework')
                if r is None:
                    continue
                low = name.lower()
                # Skip wrong-age homework interactions (e.g. teen trying child homework or vice versa)
                if 'child' in low and not is_ch:
                    continue
                if 'teen' in low and not is_teen:
                    continue
                # Prefer regular homework over ExtraCredit / PrepareForTest
                extra_pen = 1 if ('extracredit' in low or 'extra_credit' in low or 'prepare' in low) else 0
                key = (getattr(obj, 'id', id(obj)), aff)
                if key in seen:
                    continue
                seen.add(key)
                cands.append((tier_base, extra_pen, r, game.distance(sim, obj), obj, aff))

        for obj in game.inventory_objects(sim):
            consider(0, obj)
        for obj in game.lot_objects():
            consider(1, obj)

        # University students: the homework of the class that meets soonest comes first.
        courses = university.university_courses(sim.sim_info) if age == 'youngadult' or age == 'adult' or age == 'elder' else []
        if courses and cands:
            def urgency(obj):
                toks = university.object_course_tokens(obj)
                best = None
                for ctoks, minutes, done in courses:
                    if minutes is None or not (toks & ctoks):
                        continue
                    # Homework already finished for a class goes after every class that still needs it.
                    score = minutes + (100000 if done else 0)
                    if best is None or score < best:
                        best = score
                return best if best is not None else 200000
            cands = [(urgency(c[4]),) + c for c in cands]
            cands.sort(key=lambda c: (c[0], c[1], c[2], c[3], c[4]))
            self._log_uni_homework(sim, courses, cands)
            return [(c[1] * 10 + c[2] * 2 + c[3], c[5], c[6]) for c in cands]

        cands.sort(key=lambda c: (c[0], c[1], c[2], c[3]))
        return [(c[0] * 10 + c[1] * 2 + c[2], c[4], c[5]) for c in cands]

    def _log_uni_homework(self, sim, courses, ranked):
        """Write once per Sim per day how university homework was ranked (for checking in SimKit_log.txt)."""
        try:
            day = int(services.time_service().sim_now.absolute_days())
        except Exception:
            day = None
        key = ('uni_hw', sim.sim_id, day)
        if key in self._logged:
            return
        self._logged.add(key)
        parts = []
        for c in ranked[:6]:
            obj = c[5]
            nm = getattr(getattr(obj, 'definition', None), 'name', '') or type(obj).__name__
            parts.append('{} [{}] urgency={}'.format(nm, game.affordance_name(c[6]), c[0]))
        log.info('university homework for {}: classes={} order={}'.format(
            game.sim_name(sim.sim_info),
            ['{}:{}min{}'.format('/'.join(sorted(t)[:3]), m, ' done' if d else '') for t, m, d in courses],
            parts))

    def _task_candidates(self, sim, task):
        if task == 'homework':
            return self._homework_candidates(sim)
        cands = list(self._candidates(task))
        cands.sort(key=lambda c: (c[0], game.distance(sim, c[1])))
        return cands

    def _start_task(self, sim, st, task, give_up):
        if self._tick_no - st.failed_clear_tick >= 15:
            st.failed_cands.clear()
            st.failed_clear_tick = self._tick_no
        cands = self._task_candidates(sim, task)
        if not cands:
            st.status, st.note = 'waiting', 'nothing on this lot to {} with'.format(task)
            return False
        tries = 0
        limit = MAX_EAT_SCAN_PER_TICK if task == 'homework' else MAX_PUSH_TRIES_PER_TICK
        for _rank, obj, aff in cands:
            cand_key = (getattr(obj, 'id', id(obj)), aff)
            if cand_key in st.failed_cands:
                continue
            if tries >= limit:
                break
            tries += 1
            if self._push(sim, aff, obj):
                st.status, st.note = 'queued', ''
                st.target_id = getattr(obj, 'id', None)
                st.extra_affs.add(aff)
                log.info('pushed {}: {} for {}'.format(task, game.affordance_name(aff), game.sim_name(sim.sim_info)))
                return True
            st.failed_cands.add(cand_key)
        if tries:
            st.attempts += 1
            st.status, st.note = 'pending', 'the game refused every option it tried'
            if st.attempts >= give_up:
                st.status = 'gave_up'
                log.info('gave up on {} for {}'.format(task, game.sim_name(sim.sim_info)))
        else:
            st.status, st.note = 'waiting', 'nothing on this lot to {} with'.format(task)
        return False

    def _handle_eat_idle(self, sim, st, was_active, give_up):
        # Past a FORCED eat window (carried over): NEVER go back to the fridge to grab new leftovers!
        # Only let them eat a plate ALREADY in their hand (Tier -1), otherwise immediately finish!
        if self._is_carry_key(st.key) and st.mode == 'require':
            if getattr(st, 'ate_consume', False):
                st.status, st.note = 'done', ''
                return
            held = [
                (obj, aff)
                for obj in game.carried_objects(sim)
                for aff in game.object_affordances(obj, None)
                if self._is_valid_eat_aff(sim, aff, allow_quick=False) is not None
            ]
            if held and getattr(st, 'eat_grab_ticks', 0) < 2:
                st.eat_grab_ticks = getattr(st, 'eat_grab_ticks', 0) + 1
                self.note_eat_grab(sim.sim_id)
                obj, aff = held[0]
                if self._push(sim, aff, obj):
                    st.status, st.note = 'queued', 'finishing held meal'
                    st.extra_affs.add(aff)
                    return
            st.status, st.note = 'done', 'eat window ended'
            return
        if was_active:
            if st.status != 'running':
                st.attempts += 1
                st.status = 'pending'
                return
            # If we already carried over past the eat window and grabbed leftovers twice without being able to eat,
            # stop grabbing endlessly from the fridge!
            if self._is_carry_key(st.key) and getattr(st, 'grab_count', 0) >= 2 and not getattr(st, 'ate_consume', False):
                st.status, st.note = 'gave_up', 'could not eat grabbed leftovers'
                return
            # If the Sim only finished a 'Grab' step (e.g. GrabServing / GrabLeftovers) and hasn't
            # actually eaten yet, give the game a few minutes to start eating the food in hand (no new grab
            # meanwhile), and keep the eat-grab grace window active so consume_food is NEVER blocked!
            if not getattr(st, 'ate_consume', False):
                st.eat_grab_ticks = getattr(st, 'eat_grab_ticks', 0) + 1
                if st.eat_grab_ticks > 2:
                    st.status, st.note = 'done', 'grabbed food twice without eating'
                    return
                self.note_eat_grab(sim.sim_id)
                st.grab_wait_until = self._tick_no + GRAB_TO_EAT_WAIT
                st.status = 'pending'
                st.note = 'getting ready to eat'
                return
            if game.is_toddler(sim.sim_info) and not st.own_meal_done:
                st.own_meal_done = True
                pct = game.motive_percent(sim.sim_info, 'motive_Hunger')
                if pct is None or pct < NEED_FULL:
                    st.status = 'pending'
                    return self._feed_toddler_idle(sim, st, give_up)
                st.status = 'done'
                return
            # Inside a FORCED eat window: resume only if the meal was interrupted before they were full (< 80%),
            # or they are still really hungry (< 30%) - never grab a second plate when nearly full.
            pct_now = game.motive_percent(sim.sim_info, 'motive_Hunger')
            interrupted = bool(st.si is not None and getattr(st.si, 'has_been_canceled', False))
            if st.mode == 'require' and ((interrupted and (pct_now is None or pct_now < NEED_FULL)) or (pct_now is not None and pct_now < NEED_LOW)):
                st.status, st.note = 'pending', 'resuming interrupted meal'
                st.si = None
                st.ate_consume = False
                st.eat_grab_ticks = 0
                return
            st.status = 'done'
            return
        if not getattr(st, 'ate_consume', False) and self._tick_no < getattr(st, 'grab_wait_until', 0):
            st.status, st.note = 'pending', 'getting ready to eat'
            return
        # Forced or not, a Sim who is already nearly full (>= 80%) does not go for food.
        pct = game.motive_percent(sim.sim_info, 'motive_Hunger')
        if pct is not None and pct >= NEED_FULL:
            st.status, st.note = 'skipped', 'not hungry'
            return
        if getattr(self, '_eat_budget', 0) <= 0:
            st.status, st.note = 'waiting', 'waiting for a turn to eat'
            return
        if game.is_toddler(sim.sim_info):
            if st.own_meal_done:
                return self._feed_toddler_idle(sim, st, give_up)
            if self._block_others(sim, st):
                return
            self._eat_budget -= 1
            if self._start_eat(sim, st, give_up):
                return
            if st.status in ('waiting', 'pending'):
                st.own_meal_done = True
                return self._feed_toddler_idle(sim, st, give_up)
            return
        if self._block_others(sim, st):
            return
        if getattr(self, '_eat_budget', 0) <= 0:
            st.status, st.note = 'waiting', 'waiting for a turn to eat'
            return
        self._eat_budget -= 1
        self._start_eat(sim, st, give_up)

    def _feed_toddler_idle(self, sim, st, give_up):
        helper = self._pick_helper(sim)
        if helper is None:
            st.status, st.note = 'waiting', 'no adult available to feed the toddler'
            return
        if st.attempts >= give_up:
            st.status = 'gave_up'
            return
        if self._push_feed_toddler(helper, sim, st.extra_affs):
            st.helper_id = helper.sim_id
            st.status = 'queued'
            st.note = '{} is feeding the toddler'.format(game.sim_name(helper.sim_info))
            return
        st.attempts += 1
        st.status, st.note = 'waiting', 'no way to feed the toddler'

    def _handle_homework_idle(self, sim, st, was_active, give_up):
        if self._is_carry_key(st.key) and st.mode == 'require':
            st.status, st.note = 'done', ''
            return
        if was_active:
            if st.status != 'running':
                st.attempts += 1
                st.status = 'pending'
                return
            interrupted = bool(st.si is not None and getattr(st.si, 'has_been_canceled', False))
            if st.mode == 'require' and interrupted:
                st.status, st.note = 'pending', 'resuming interrupted homework'
                st.si = None
                return
            st.status = 'done'
            return
        if st.mode == 'suggest' and not self._task_candidates(sim, 'homework'):
            st.status, st.note = 'skipped', 'no homework'
            return
        if self._block_others(sim, st):
            return
        self._start_task(sim, st, 'homework', give_up)

    def _push_work_action(self, sim, st, actions):
        tries = 0
        for aff, kind, flt, _obj in actions:
            if work.is_picker(aff):
                continue
            if kind == 'self':
                if tries >= MAX_PUSH_TRIES_PER_TICK:
                    break
                tries += 1
                if self._push(sim, aff, sim):
                    st.extra_affs.add(aff)
                    st.target_id = getattr(sim, 'id', None)
                    self._log_work(sim, aff)
                    return True
                continue
            targets = []
            try:
                targets += [o for o in game.inventory_objects(sim) if work.filter_matches(flt, o)]
                targets += [o for o in game.lot_objects() if work.filter_matches(flt, o)]
            except Exception:
                pass
            targets.sort(key=lambda o: game.distance(sim, o))
            for target in targets:
                if tries >= MAX_PUSH_TRIES_PER_TICK:
                    break
                tries += 1
                if self._push(sim, aff, target):
                    st.extra_affs.add(aff)
                    st.target_id = getattr(target, 'id', None)
                    self._log_work(sim, aff)
                    return True
        return False

    def _log_work(self, sim, aff):
        key = ('work', sim.sim_id, game.affordance_name(aff))
        if key not in self._logged:
            self._logged.add(key)
            log.info('work task started for {}: {}'.format(game.sim_name(sim.sim_info), game.affordance_name(aff)))

    def _handle_work(self, sim, st, running, queued, give_up):
        if running or queued:
            st.status = 'running' if running else 'queued'
            if running:
                st.si = running[0]
            return
        if st.status in ('done', 'skipped', 'cancelled', 'gave_up'):
            return
        if self._is_carry_key(st.key) and st.mode == 'require':
            st.status, st.note = 'done', ''
            return
        was_active = st.status in ('running', 'queued')
        info = sim.sim_info
        at_work, work_time = work.work_status(info)
        if at_work:
            st.status, st.note = 'running', 'at work'
            st.work_sent = False
            return
        if work_time:
            if st.work_sent:
                st.status, st.note = 'running', 'going to work'
                return
            r = game.career_go_to_work(info)
            if r is True:
                st.status, st.note = 'running', 'going to work'
                st.work_sent = True
                return
            if r is False:
                st.attempts += 1
                st.status, st.note = 'pending', 'could not send to work'
                if st.attempts >= give_up:
                    st.status = 'gave_up'
                return
        else:
            st.work_sent = False
        if was_active:
            if st.status != 'running':
                st.attempts += 1
            st.status = 'pending'
        actions, incomplete = work.plan_actions(info)
        if not actions:
            if st.mode == 'suggest':
                st.status = 'skipped'
                st.note = 'no work task found' if incomplete else 'no career tasks'
            elif incomplete:
                st.status, st.note = 'waiting', 'no interaction found for career goals'
            else:
                st.status = 'done'
            return
        if self._block_others(sim, st):
            return
        if st.attempts >= give_up:
            st.status = 'gave_up'
            return
        if self._push_work_action(sim, st, actions):
            st.status, st.note = 'queued', 'working on career tasks'
            st.attempts = 0
            return
        st.attempts += 1
        st.status, st.note = 'pending', 'could not start a career task'
        if st.attempts >= give_up:
            st.status = 'gave_up'
            log.info('gave up on work for {}'.format(game.sim_name(info)))

    def _handle(self, sim, st, settings):
        if st.status in ('done', 'skipped', 'cancelled', 'gave_up'):
            return
        if self.is_claimed_by_higher_priority(sim.sim_id):
            if st.status not in ('done', 'skipped', 'cancelled', 'gave_up'):
                st.status = 'waiting'
                st.note = 'caring for baby/toddler'
            return
        if self.is_emergency_feeder(sim.sim_id):
            st.note = 'feeding a hungry baby/toddler'
            return
        give_up = int(settings.get('give_up_after_failed_attempts', 6))
        running, queued = self._task_sis(sim, st)
        if st.si is None and (running or queued):
            st.si = (running or queued)[0]
        for si in running + queued:
            try:
                st.seen_sis.add(si)
            except TypeError:
                pass
        # The player's cancel can land on ANY interaction of the task, not only the first one we noticed
        # (bunk beds chain climb -> sleep -> climb, so the cancelled one is often not st.si).
        user_cancelled = (st.si is not None and game.was_user_canceled(st.si)) or any(
            game.was_user_canceled(si) for si in list(st.seen_sis))
        if user_cancelled:
            # If the player interrupted a FORCED task by giving a temporary order (e.g. go to toilet),
            # wait for the player's order to finish and RESUME the forced task instead of abandoning it!
            if st.mode == 'require' and self._player_others(sim, st):
                st.si = None
                st.seen_sis = weakref.WeakSet()
                st.status, st.note = 'waiting', 'following your order'
                return
            st.status, st.note = 'cancelled', 'cancelled by player'
            log.info('player cancelled {} for {}'.format(st.task, game.sim_name(sim.sim_info)))
            return
        if not running and not queued and self._tend_first(sim, st):
            return
        if st.task == 'shower':
            return self._handle_shower(sim, st, running, queued, give_up)
        if st.task == 'work':
            return self._handle_work(sim, st, running, queued, give_up)
        if running or queued:
            st.status = 'running' if running else 'queued'
            if running:
                st.si = running[0]
                if st.task == 'eat':
                    cur_eat_nm = game.affordance_name(getattr(running[0], 'affordance', None)).lower()
                    if any(w in cur_eat_nm for w in ('grab', 'leftover')):
                        self.note_eat_grab(sim.sim_id)
                    if not any(w in cur_eat_nm for w in ('grab', 'leftover')):
                        st.ate_consume = True
                        self.note_eat_grab(sim.sim_id)
                if st.task == 'sleep':
                    cur_aff = getattr(running[0], 'affordance', None)
                    cur_name = game.affordance_name(cur_aff)
                    is_sleep_si = self.classifier.matches(cur_name, 'sleep') and cur_aff not in st.feed_affs
                    if is_sleep_si:
                        st.has_slept = True
                        self._remember_bed(st, running[0])
                        self.clear_toilet_trip(sim.sim_id)
                        if st.mode == 'require':
                            # Only hold energy below full INSIDE the sleep window; once carried over past wake-up time,
                            # let energy fill naturally so the Sim chooses when to wake up on their own!
                            if not self._is_carry_key(st.key):
                                game.keep_energy_below_full(sim)
                        else:
                            self._maybe_sleep_hunger_running(sim, st, running)
                if st.task in activities.TASKS:
                    activities.on_running(self, sim, st)
            return
        if st.task == 'sleep' and st.mode == 'suggest':
            if self._maybe_sleep_hunger_idle(sim, st):
                return
        # Still on the toilet or getting off it (toilet posture, standing up from it, flushing): a task pushed now
        # goes in front of getting up and leaves the Sim sitting on the toilet. Wait until they are off it.
        if self._on_toilet(sim):
            self.note_toilet_trip(sim.sim_id)
            st.status, st.note = 'waiting', 'using toilet'
            return
        was_active = st.status in ('running', 'queued')
        if st.task == 'sleep':
            return self._handle_sleep_idle(sim, st, was_active)
        if st.task == 'eat':
            return self._handle_eat_idle(sim, st, was_active, give_up)
        if st.task == 'homework':
            return self._handle_homework_idle(sim, st, was_active, give_up)
        if st.task in activities.TASKS:
            return activities.handle_idle(self, sim, st, was_active, give_up)

    def _candidates(self, task):
        if task not in self._tick_cache:
            found = []
            for obj in game.lot_objects():
                for aff in game.object_affordances(obj, None):
                    if classify.is_picker_affordance(aff):
                        continue
                    r = self.classifier.rank(game.affordance_name(aff), task)
                    if r is not None:
                        found.append((r, obj, aff))
            self._tick_cache[task] = found
        return self._tick_cache[task]

    def _end_block(self, sim, st):
        self.showers.remove(sim.sim_id)
        if st.task == 'eat':
            # Block ended without carry-over -> clear eat-grab grace window so eating stops immediately!
            self._eat_grab_tick.pop(sim.sim_id, None)
        if st.mode != 'require':
            # Only what this module queued: an interaction the player queued themselves (e.g. cuddle in bed) stays.
            running, queued = self._task_sis(sim, st)
            for si in queued:
                if self._is_pushed(si):
                    game.cancel(si, 'SimSchedules: block ended')
            return
        running, queued = self._task_sis(sim, st)
        for si in running + queued:
            # Something fun the player chose, or a dish the schedule did not start, stays.
            if st.task == 'cooking' and not st.extra_affs:
                continue
            if st.task in ('recreation', 'exercise') and game.is_user_directed(si) and not self._is_pushed(si):
                continue
            game.cancel(si, 'SimSchedules: block ended')
        if st.task == 'sleep' and not self._is_carry_key(st.key):
            # A forced sleep that may not carry over must really end: the game can defer or refuse the cancel
            # (e.g. mid posture change), so keep checking for a few minutes that the Sim actually got up.
            self._wake[sim.sim_id] = {
                'until': self._tick_no + WAKE_FOLLOWUP_TICKS,
                'tries': 0,
                'affs': set(st.extra_affs),
            }
        if st.helper_id and st.helper_id != sim.sim_id:
            helper = self._sim_by_id(st.helper_id)
            if helper is not None:
                for si, _r in list(game.sim_interactions(helper)):
                    aff = getattr(si, 'affordance', None)
                    if aff in st.extra_affs:
                        game.cancel(si, 'SimSchedules: block ended')

    def _wake_watchdog(self):
        for sid in list(self._wake):
            w = self._wake[sid]
            if self._tick_no > w['until']:
                del self._wake[sid]
                continue
            st = self.states.get(sid)
            if st is not None and st.task == 'sleep' and st.status not in ('done', 'skipped', 'cancelled', 'gave_up'):
                # A new sleep block started: that one is in charge now.
                del self._wake[sid]
                continue
            sim = self._sim_by_id(sid)
            if sim is None:
                del self._wake[sid]
                continue
            sleeping = []
            for si, _r in list(game.sim_interactions(sim)):
                aff = getattr(si, 'affordance', None)
                if aff is None:
                    continue
                if aff not in w['affs'] and not self.classifier.matches(game.affordance_name(aff), 'sleep'):
                    continue
                # Leave alone a sleep the player ordered after the block ended.
                if game.is_user_directed(si) and not self._is_pushed(si):
                    continue
                sleeping.append(si)
            if not sleeping:
                del self._wake[sid]
                continue
            for si in sleeping:
                game.cancel(si, 'SimSchedules: sleep time is over', as_user=w['tries'] >= 1)
            w['tries'] += 1
            log.info('sleep window over: waking {} (try {})'.format(game.sim_name(sim.sim_info), w['tries']))

    def live_sim_state(self, sim_info, sim):
        sid = sim_info.sim_id
        name = game.sim_name(sim_info)
        st = self.states.get(sid)
        if sim is not None:
            scheds = [s.name for s in self.schedules_for(sim)]
        else:
            norm = schedule.norm_name(name)
            scheds = [s.name for s in self.schedules if sid in s.member_ids or norm in s.member_names]
        return {
            'schedules': scheds,
            'task': st.task if st else None,
            'mode': st.mode if st else None,
            'status': st.status if st else 'free',
            'note': st.note if st else '',
        }

    def status_lines(self):
        lines = []
        for sim in sorted(game.instanced_sims(), key=lambda s: game.sim_name(s.sim_info)):
            name = game.sim_name(sim.sim_info)
            scheds = self.schedules_for(sim)
            st = self.states.get(sim.sim_id)
            if not scheds:
                continue
            where = ', '.join(s.name if s.enabled else s.name + i18n.L('status_off_suffix') for s in scheds)
            if st is None:
                lines.append(i18n.L('status_free', name, where))
                continue
            lines.append(i18n.L('status_line', name, where, st.task, st.status, ' ({})'.format(st.note) if st.note else ''))
        return lines or [i18n.L('status_none')]


RUNNER = Runner()
