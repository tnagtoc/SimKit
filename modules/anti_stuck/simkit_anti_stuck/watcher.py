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

The clock counts game time, and MIN_REAL_SECONDS of real time must have passed as well: when the game runs fast, 15 game
minutes can be a few seconds. A new order from the player starts the clock again. Sims are checked once a game minute.

A stuck Sim is reset (as the game's resetSim cheat does). That clears everything they were doing or had queued, so all of
it is noted first and put back in the same order right after: a dish is picked up where it was left, anything else is
started again as it was. The same goes for others whom the game resets along with them. The game locks the queue until
the reset is over, and refuses anything put in before that, so it waits for the lock to go. If they get stuck on the same
thing again within AGAIN_MINUTES, it goes to the end so that the rest gets its turn; only something
they came up with themselves is dropped. If there was nothing to put back, the game's autonomy is run at once. It has to be asked: the game treats a
reset like an order from the player and keeps the Sim standing for a while (5 game minutes in its tuning) before they do
anything on their own.
Infants and babies are left alone: they cannot move or fill their needs by themselves.
"""
import time

from simkit_core import game, log

STUCK_MINUTES = 15
AGAIN_MINUTES = 60
MIN_REAL_SECONDS = 12
RISE = 1e-4


def _now_minutes():
    try:
        import services
        return float(services.time_service().sim_now.absolute_minutes())
    except Exception:
        return None


_real_seconds = time.monotonic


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
_GAME_SOURCES = ('SOURCE_POSTURE_GRAPH', 'SOURCE_BODY_CANCEL_AOP', 'SOURCE_CARRY_CANCEL_AOP', 'SOURCE_VEHICLE_CANCEL_AOP',
                 'SOURCE_SOCIAL_ADJUSTMENT', 'SOURCE_GET_COMFORTABLE', 'SOURCE_REACTION')


class Task(object):
    """One thing a Sim was doing or had queued, with what is needed to start it again."""
    def __init__(self, si):
        self.aff = getattr(si, 'affordance', None)
        self.name = game.affordance_name(self.aff)
        self.target = getattr(si, 'target', None)
        self.dish = getattr(getattr(si, 'process', None), 'current_ico', None)
        self.context = getattr(si, 'context', None)
        self.params = dict(getattr(si, 'interaction_parameters', None) or {})
        self.by_player = game.is_user_directed(si)
        self.own_idea = game.is_autonomous(si) and not self.by_player
        self.key = (self.name, getattr(self.target, 'id', None))


def _is_task(si):
    aff = getattr(si, 'affordance', None)
    name = game.affordance_name(aff).lower()
    if not name or not getattr(aff, 'is_super', True) or _posture_only(name):
        return False
    source = getattr(getattr(si, 'context', None), 'source', None)
    if source is not None:
        # steps the game itself adds on the way (getting up, putting down): it adds them again when needed
        if any(source == getattr(game.InteractionContext, s, None) for s in _GAME_SOURCES):
            return False
    if game.is_user_directed(si):
        return True
    return not getattr(getattr(si, 'target', None), 'is_sim', False) and not any(w in name for w in _NOT_A_TASK)


def tasks(sim):
    """Everything the Sim is doing and has queued, in order."""
    out = []
    dishes = set()
    try:
        for si, _running in list(game.sim_interactions(sim)):
            if not _is_task(si):
                continue
            task = Task(si)
            if task.dish is not None:
                if id(task.dish) in dishes:
                    continue     # the steps of one dish are one thing
                dishes.add(id(task.dish))
            out.append(task)
    except Exception:
        game.warn_once('anti_stuck_tasks', '[anti_stuck] could not read what a Sim was doing')
    return out


def _start(sim, task, aff, target, params):
    """Put it at the end of the queue, from the same source (player, schedule, autonomy) as before."""
    try:
        context = task.context.clone_for_sim(sim, insert_strategy=game.QueueInsertStrategy.LAST, must_run_next=False,
                                             continuation_id=None, group_id=None)
        res = sim.push_super_affordance(aff, target, context, **params)
        if game._exec_succeeded(res):
            return True
    except Exception:
        game.warn_once(('anti_stuck_start', task.name), '[anti_stuck] could not queue {} as it was'.format(task.name))
    return game.push(sim, aff, target)


def _put_back(sim, task):
    if task.dish is not None:
        context = game.make_context(sim)
        for a in game.object_affordances(task.dish, context):
            if 'resume' in game.affordance_name(a).lower() and _start(sim, task, a, task.dish, {}):
                return True
        return False
    return _start(sim, task, task.aff, task.target, task.params)


def _still_resetting(sim):
    return not getattr(sim, 'is_simulating', True) or bool(getattr(getattr(sim, 'queue', None), 'locked', False))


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
        self.clear()

    def clear(self):
        self.after = {}    # sim_id -> the tasks to put back once the reset is done
        self.last = {}     # sim_id -> (key of the task they were last stuck on, game minute)
        self.seen = {}     # sim_id -> {'since', 'real', 'pos', 'vals', 'acts', 'orders'}
        self.minute = None   # game minute of the last check
        self.clock = None    # game time and real time of the last tick
        self.real = 0.0      # real seconds during which the game clock moved

    def tick(self):
        now = _now_minutes()
        if now is None:
            return
        real = _real_seconds()
        if self.clock is not None and now != self.clock[0]:
            self.real += min(max(real - self.clock[1], 0.0), 5.0)
        self.clock = (now, real)
        check = self.minute != int(now)
        if not check and not self.after:
            return
        self.minute = int(now)
        sims = {}
        for sim in list(game.instanced_sims()):
            info = getattr(sim, 'sim_info', None)
            sid = getattr(sim, 'sim_id', None)
            if info is None or sid is None or _too_young(info):
                continue
            sims[sid] = sim
        for sid, sim in sims.items():
            try:
                if sid in self.after:
                    if _still_resetting(sim):
                        continue
                    self._go_on(sim, self.after.pop(sid))
                    self.seen.pop(sid, None)
                if check:
                    self._check(sim, sid, now, sims)
            except Exception:
                game.warn_once('anti_stuck_check', '[anti_stuck] could not check a Sim')
        for known in (self.seen, self.after, self.last):
            for sid in list(known):
                if sid not in sims:
                    del known[sid]

    def _check(self, sim, sid, now, sims):
        pos = _pos_key(sim)
        vals = readings(sim)
        acts = activity(sim)
        todo = tasks(sim)
        orders = set(t.key for t in todo if t.by_player)
        rec = self.seen.get(sid)
        if (rec is None or now < rec['since'] or pos != rec['pos'] or _went_up(rec['vals'], vals)
                or _went_on(rec['acts'], acts) or orders - rec['orders']):
            self.seen[sid] = {'since': now, 'real': self.real, 'pos': pos, 'vals': vals, 'acts': acts, 'orders': orders}
            return
        rec['vals'] = vals
        rec['acts'].update(acts)
        if now - rec['since'] < STUCK_MINUTES or self.real - rec['real'] < MIN_REAL_SECONDS:
            return
        others = {oid: tasks(o) for oid, o in sims.items() if oid != sid and oid not in self.after}
        if self._reset(sim):
            if todo:
                first = todo[0]
                old_key, when = self.last.get(sid, (None, now))
                self.last[sid] = (first.key, now)
                if old_key == first.key and now - when < AGAIN_MINUTES:
                    todo = todo[1:] + ([] if first.own_idea else [first])
            self.after[sid] = todo
            for oid, others_todo in others.items():
                if _still_resetting(sims[oid]):
                    self.after[oid] = others_todo
        self.seen.pop(sid, None)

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

    def _go_on(self, sim, todo):
        have = set(t.key for t in tasks(sim))   # the schedule or the game may already have given them some of it
        done, failed = [], []
        for task in todo:
            if task.key not in have:
                (done if _put_back(sim, task) else failed).append(task.name)
        who = game.sim_name(sim.sim_info)
        if done:
            log.info('[anti_stuck] {} goes on with {}'.format(who, ', '.join(done)))
        if failed:
            log.info('[anti_stuck] {} could not go on with {}'.format(who, ', '.join(failed)))
        if done or have:
            return
        try:
            sim.run_full_autonomy_next_ping()
        except Exception:
            game.warn_once('anti_stuck_autonomy', '[anti_stuck] could not run autonomy after a reset')


WATCHER = Watcher()
