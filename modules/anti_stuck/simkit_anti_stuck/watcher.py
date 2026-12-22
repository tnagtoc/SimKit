"""防卡住: finds Sims who are stuck and resets them.

A Sim is stuck when, for STUCK_MINUTES of game time, all of these hold:
  * they have not moved (their position, to the nearest half metre, and floor stay the same);
  * the progress of what they are doing has not gone up (progress statistics on the Sim, e.g. homework, and on the
    objects of their running interactions and what they are crafting, e.g. a dish being cooked);
  * none of their needs (motive_ commodities) has gone up;
  * none of their skills has gone up.
Needs going down, as they do over time, does not count as change.

A stuck Sim is reset (as the game's resetSim cheat does): everything they were doing or had queued is cleared. Then
nothing more is pushed from here: the schedules module sees the Sim idle and sends them to their scheduled task
again, and outside a schedule the game's autonomy picks what to do from their needs.
Infants and babies are left alone: they cannot move or fill their needs by themselves.
"""
from simkit_core import game, log

STUCK_MINUTES = 30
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


def _went_up(before, now):
    for key, v in now.items():
        old = before.get(key)
        if old is None or v > old + RISE:
            return True
    return False


class Watcher(object):
    def __init__(self):
        self.seen = {}   # sim_id -> {'since': game minute, 'pos': position key, 'vals': last readings}

    def clear(self):
        self.seen = {}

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

    def _check(self, sim, sid, now):
        pos = _pos_key(sim)
        vals = readings(sim)
        rec = self.seen.get(sid)
        if rec is None or now < rec['since'] or pos != rec['pos'] or _went_up(rec['vals'], vals):
            self.seen[sid] = {'since': now, 'pos': pos, 'vals': vals}
            return
        rec['vals'] = vals
        if now - rec['since'] < STUCK_MINUTES:
            return
        self._reset(sim)
        self.seen[sid] = {'since': now, 'pos': _pos_key(sim), 'vals': readings(sim)}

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
        except Exception:
            log.error('[anti_stuck] could not reset {}'.format(game.sim_name(getattr(sim, 'sim_info', None))))


WATCHER = Watcher()
