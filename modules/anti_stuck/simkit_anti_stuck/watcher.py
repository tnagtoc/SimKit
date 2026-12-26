"""防卡住: finds Sims who are stuck and resets them.

A Sim is stuck when, for STUCK_MINUTES of game time, all of these hold:
  * they have not moved (their position, to the nearest half metre, and floor stay the same);
  * the progress of what they are doing has not gone up (progress statistics on the Sim, e.g. homework, and on the
    objects of their running interactions and what they are crafting, e.g. a dish being cooked);
  * none of their needs (motive_ commodities) has gone up;
  * none of their skills has gone up;
  * the dish they are making has not got further (its step or turn), and the food or drink they are having has not
    got less;
  * they have not started a new action as part of what they are doing (a bite, a stir, a line in a chat). The idle
    animations of just standing or sitting do not count.
Needs going down, as they do over time, does not count as change.

A stuck Sim is reset (as the game's resetSim cheat does), which clears everything they were doing or had queued. Right
after that they go on with what they had not finished: a dish is picked up where it was left, anything else is started
again on the same object. If there was nothing, it cannot be started, or they got stuck on that very thing again
within AGAIN_MINUTES, the game's autonomy is run at once. It has to be asked: the game treats a reset like an order from
the player and keeps the Sim standing for a while (5 game minutes in its tuning) before they do anything on their own.
Infants and babies are left alone: they cannot move or fill their needs by themselves.
"""
from simkit_core import game, log

STUCK_MINUTES = 15
AGAIN_MINUTES = 60
RISE = 1e-4


def _now_minutes():
    try:
        import services
        return float(services.time_service().sim_now.absolute_minutes())
    except Exception:
        return None


def _pos_key(sim):
    try:
        p = sim.position
        return (round(float(p.x) * 2), round(float(p.z) * 2), getattr(sim, 'level', None))
    except Exception:
        return None


def _stat_name(stat):
    t = getattr(stat, 'stat_type', None) or type(stat)
    return (getattr(t, '__name__', '') or '').lower()


def _stats(obj):
    out = []
    for attr in ('statistic_tracker', 'commodity_tracker'):
        try:
            tr = getattr(obj, attr, None)
        except Exception:
            tr = None
        if tr is None:
            continue
        try:
            items = list(iter(tr))
        except Exception:
            try:
                items = list(getattr(tr, '_statistics', {}).values())
            except Exception:
                items = []
        out.extend(s for s in items if s is not None)
    return out


def _value(stat):
    try:
        return float(stat.get_value())
    except Exception:
        return None


def _is_progress(name):
    return 'progress' in name or 'homework' in name


def _too_young(sim_info):
    if game.is_infant(sim_info):
        return True
    try:
        from sims.sim_info_types import Age
        return sim_info.age == Age.BABY
    except Exception:
        return False


def readings(sim):
    """{key: value} for everything whose rise means the Sim is getting somewhere."""
    out = {}
    info = getattr(sim, 'sim_info', None)
    if info is None:
        return out
    for stat in _stats(info):
        name = _stat_name(stat)
        if name.startswith('motive_') or _is_progress(name):
            v = _value(stat)
            if v is not None:
                out[('sim', name)] = v
    try:
        for skill in list(info.all_skills()):
            v = _value(skill)
            if v is not None:
                out[('skill', _stat_name(skill))] = v
    except Exception:
        pass
    objs = []
    try:
        for si, running in game.sim_interactions(sim):
            if not running:
                continue
            tgt = getattr(si, 'target', None)
            if tgt is not None and not getattr(tgt, 'is_sim', False):
                objs.append(getattr(tgt, 'part_owner', None) or tgt)
            proc = getattr(si, 'crafting_process', None)
            ico = getattr(proc, 'current_ico', None) if proc is not None else None
            if ico is not None:
                objs.append(ico)
    except Exception:
        pass
    for obj in objs:
        oid = getattr(obj, 'id', None) or id(obj)
        for stat in _stats(obj):
            name = _stat_name(stat)
            if _is_progress(name):
                v = _value(stat)
                if v is not None:
                    out[('obj', oid, name)] = v
    return out


def _posture_only(name):
    name = name.lower()
    return 'stand' in name or name.startswith(('seating_sit', 'generic_sit', 'sit_'))


def activity(sim):
    """What changes while the Sim is really doing something: how far the dish is, how much food is left, and the
    action playing right now."""
    out = {}
    try:
        for si, running in game.sim_interactions(sim):
            if not running:
                continue
            proc = getattr(si, 'process', None)
            if proc is not None:
                for attr in ('phase_index', '_current_turn', 'get_progress'):
                    try:
                        v = getattr(proc, attr)
                        out[('craft', attr)] = v() if callable(v) else v
                    except Exception:
                        pass
            tgt = getattr(si, 'target', None)
            if tgt is not None and not getattr(tgt, 'is_sim', False):
                for stat in _stats(tgt):
                    if _stat_name(stat) == 'commodity_object_consumable':
                        out[('food', getattr(tgt, 'id', None) or id(tgt))] = _value(stat)
    except Exception:
        pass
    try:
        now = sim.queue.running
        if now is not None and not now.is_super:
            sup = getattr(now, 'super_interaction', None)
            if sup is not None and not _posture_only(game.affordance_name(getattr(sup, 'affordance', None))):
                out['action'] = now.id
    except Exception:
        pass
    return out


_NOT_A_TASK = ('chat', 'reaction', 'distress', 'picker', 'idle', 'becarried', 'be_carried', 'adjustment')


def unfinished(sim):
    """(affordance, target, dish) of what the Sim was doing or was about to do, or None. What the player asked for
    comes first, then what is running, then what is queued."""
    best = None
    try:
        for i, (si, running) in enumerate(list(game.sim_interactions(sim))):
            aff = getattr(si, 'affordance', None)
            name = game.affordance_name(aff).lower()
            if not getattr(aff, 'is_super', True) or _posture_only(name) or any(w in name for w in _NOT_A_TASK):
                continue
            target = getattr(si, 'target', None)
            if getattr(target, 'is_sim', False):
                continue
            dish = getattr(getattr(si, 'process', None), 'current_ico', None)
            rank = (not game.is_user_directed(si), dish is None, not running, i)
            if best is None or rank < best[0]:
                best = (rank, (aff, target, dish))
    except Exception:
        game.warn_once('anti_stuck_unfinished', '[anti_stuck] could not read what a Sim was doing')
    return best[1] if best else None


def _task_key(task):
    return (game.affordance_name(task[0]), getattr(task[1], 'id', None)) if task else None


def _go_on_with(sim, task):
    """Start the unfinished task again. Returns the name of what was started, or None."""
    aff, target, dish = task
    if dish is not None:
        context = game.make_context(sim)
        for a in game.object_affordances(dish, context):
            if 'resume' in game.affordance_name(a).lower() and game.push(sim, a, dish):
                return game.affordance_name(a)
        return None
    return game.affordance_name(aff) if game.push(sim, aff, target) else None


def _went_on(before, now):
    """True if any of it is new or different; something ending is not a sign of life."""
    return any(before.get(k) != v for k, v in now.items())


def _went_up(before, now):
    for key, v in now.items():
        old = before.get(key)
        if old is None or v > old + RISE:
            return True
    return False


class Watcher(object):
    def __init__(self):
        self.after = {}  # sim_id -> what to go on with once the reset is done (None: nothing)
        self.last = {}   # sim_id -> (key of the task they were last stuck on, game minute)
        self.seen = {}   # sim_id -> {'since': game minute, 'pos': position key, 'vals': last readings, 'acts': last activity}

    def clear(self):
        self.seen = {}
        self.after = {}
        self.last = {}

    def tick(self):
        now = _now_minutes()
        if now is None:
            return
        alive = set()
        for sim in list(game.instanced_sims()):
            info = getattr(sim, 'sim_info', None)
            sid = getattr(sim, 'sim_id', None)
            if info is None or sid is None or _too_young(info):
                continue
            alive.add(sid)
            try:
                self._check(sim, sid, now)
            except Exception:
                game.warn_once('anti_stuck_check', '[anti_stuck] could not check a Sim')
        for sid in list(self.seen):
            if sid not in alive:
                del self.seen[sid]
                self.after.pop(sid, None)
                self.last.pop(sid, None)

    def _check(self, sim, sid, now):
        if sid in self.after:
            if not getattr(sim, 'is_simulating', True):
                return   # the reset is still going on
            self._go_on(sim, self.after.pop(sid))
        pos = _pos_key(sim)
        vals = readings(sim)
        acts = activity(sim)
        rec = self.seen.get(sid)
        if (rec is None or now < rec['since'] or pos != rec['pos'] or _went_up(rec['vals'], vals)
                or _went_on(rec['acts'], acts)):
            self.seen[sid] = {'since': now, 'pos': pos, 'vals': vals, 'acts': acts}
            return
        rec['vals'] = vals
        rec['acts'].update(acts)
        if now - rec['since'] < STUCK_MINUTES:
            return
        task = unfinished(sim)
        key = _task_key(task)
        old_key, when = self.last.get(sid, (None, now))
        if key is not None and old_key == key and now - when < AGAIN_MINUTES:
            task = None
        if self._reset(sim):
            self.last[sid] = (key, now)
            self.after[sid] = task
        self.seen[sid] = {'since': now, 'pos': _pos_key(sim), 'vals': readings(sim), 'acts': activity(sim)}

    def _reset(self, sim):
        doing = []
        try:
            doing = [game.affordance_name(getattr(si, 'affordance', None)) for si, _r in game.sim_interactions(sim)]
        except Exception:
            pass
        try:
            from objects.object_enums import ResetReason
            sim.reset(ResetReason.RESET_EXPECTED, None, 'SimKit anti-stuck')
            log.info('[anti_stuck] {} was stuck for {} game minutes ({}); reset'.format(
                game.sim_name(sim.sim_info), STUCK_MINUTES, ', '.join(doing) or 'doing nothing'))
            return True
        except Exception:
            log.error('[anti_stuck] could not reset {}'.format(game.sim_name(getattr(sim, 'sim_info', None))))
            return False

    def _go_on(self, sim, task):
        if unfinished(sim) is not None:
            return   # the schedule or the game has already given them something
        started = _go_on_with(sim, task) if task is not None else None
        if started:
            log.info('[anti_stuck] {} goes on with {}'.format(game.sim_name(sim.sim_info), started))
            return
        try:
            sim.run_full_autonomy_next_ping()
        except Exception:
            game.warn_once('anti_stuck_autonomy', '[anti_stuck] could not run autonomy after a reset')


WATCHER = Watcher()
