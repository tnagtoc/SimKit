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

Animations: a stuck Sim has a blank face, because the game sends them no more animations (the face itself is only known to
the graphics side of the game, but every animation it is sent passes through here). So a new animation counts as doing
something, unless the Sim is doing nothing while something queued does not start. A Sim who is animated but has nothing at all to do is
not reset: only their autonomy is asked to run.

Timers: many activities (shaving takes 10 to 120 minutes) are one looping animation, during which nothing changes, and
end when the game's own timer for them runs out. While that timer runs, the Sim is not stuck.

The whole game standing still: all Sims share one timeline. If one of them keeps it busy at the same moment without end,
time stands still for everybody while the game clock goes on. After FROZEN_SECONDS of that, whoever keeps it busy is reset
(one at a time). When it is over the game makes up for the lost time several times as fast; nobody is judged
meanwhile, as hours of game time go by in seconds.
"""
import time

from simkit_core import game, log
from simkit_core.injector import inject_method

STUCK_MINUTES = 15
AGAIN_MINUTES = 60
MIN_REAL_SECONDS = 12
RISE = 1e-4
FROZEN_SECONDS = 10
FROZEN_CHECKS = 6            # the game must have kept running all that time (checked once a second)
BEHIND_MINUTES = 5           # further behind the game clock than this, and gaining on it: making up for lost time
ANIMATED_ATTR = '_simkit_animated'      # on a Sim: how many animations they have been sent

try:
    from sims.sim import Sim

    @inject_method(Sim, 'update_reference_arb')
    def _on_animation(original, self, *args, **kwargs):
        try:
            setattr(self, ANIMATED_ATTR, getattr(self, ANIMATED_ATTR, 0) + 1)
        except Exception:
            pass
        return original(self, *args, **kwargs)
except Exception:
    game.warn_once('anti_stuck_animation', '[anti_stuck] could not watch animations')


def _now_minutes():
    try:
        import services
        return float(services.time_service().sim_now.absolute_minutes())
    except Exception:
        return None


_real_seconds = time.monotonic


def _behind():
    """Game minutes the Sims are behind the game clock; None while the game is paused."""
    try:
        import services
        from clock import ClockSpeedMode
        clock = services.game_clock_service()
        if clock.clock_speed == ClockSpeedMode.PAUSED:
            return None
        return float((clock.now() - services.time_service().sim_now).in_minutes())
    except Exception:
        return None


def _keeping_busy():
    """Everyone (Sims, rarely objects) with work due at the very moment the timeline stands at."""
    out = {}
    try:
        import services
        timeline = services.time_service().sim_timeline
        for handle in list(timeline.heap):
            element = handle.element
            if element is None or handle.when > timeline.now:
                continue
            for _ in range(200):
                parent = getattr(element, '_parent_handle', None)
                if parent is None or parent.element is None:
                    break
                element = parent.element
            obj = getattr(element, 'obj', None)      # a ResettableElement, the root of whatever a Sim does
            if obj is not None and hasattr(obj, 'reset'):
                out[obj.id] = obj
    except Exception:
        game.warn_once('anti_stuck_busy', '[anti_stuck] could not read the timeline')
    return out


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
        # as it was asked for: some interactions add parameters of their own when made, and fail if given them
        self.params = dict(getattr(getattr(si, 'aop', None), 'interaction_parameters', None) or {})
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
    dishes, known = set(), set()
    try:
        for si, _running in list(game.sim_interactions(sim)):
            if id(si) in known or not _is_task(si):      # one that is running can still be in the queue as well
                continue
            known.add(id(si))
            task = Task(si)
            if task.dish is not None:
                if id(task.dish) in dishes:
                    continue     # the steps of one dish are one thing
                dishes.add(id(task.dish))
            out.append(task)
    except Exception:
        game.warn_once('anti_stuck_tasks', '[anti_stuck] could not read what a Sim was doing')
    return out


def _in_ww_scene(sim):
    """WickedWhims plays its scenes in its own way: they stand still for as long as it likes."""
    try:
        doing = [si for si, running in game.sim_interactions(sim) if running]
        doing.append(getattr(getattr(sim, 'queue', None), 'running', None))
        names = [game.affordance_name(getattr(si, 'affordance', None)).lower() for si in doing if si is not None]
        return any('wickedwhims' in n and 'sex_animation' in n for n in names)
    except Exception:
        return False


def _kept_waiting(sim):
    """True if the Sim is doing nothing while something queued has not started."""
    try:
        both = [(si, running) for si, running in game.sim_interactions(sim) if _is_task(si)]
        return bool(both) and not any(running for _si, running in both)
    except Exception:
        return False


def _on_timer(sim):
    """True while something the Sim is doing has a timer running that will end it."""
    try:
        for si, running in game.sim_interactions(sim):
            if not running or getattr(si, 'is_finishing', False) or \
                    _posture_only(game.affordance_name(getattr(si, 'affordance', None))):
                continue
            for group in getattr(si, '_conditional_action_manager', None) or ():
                action = getattr(getattr(group, 'conditional_action', None), 'interaction_action', None)
                if 'EXIT' not in str(getattr(action, 'name', action)):
                    continue
                for cond in group:
                    if hasattr(cond, '_interval') and getattr(cond, '_handle', None) is not None and not cond.satisfied:
                        return True
    except Exception:
        game.warn_once('anti_stuck_timer', '[anti_stuck] could not read the timer of an activity')
    return False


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
        self.behind = 0.0    # how far behind the game clock the Sims were at the last tick
        self.frozen = None   # while time stands still: {'since', 'checks', 'busy': {id: times seen}, 'reset': ids}

    def tick(self):
        now = _now_minutes()
        if now is None:
            return
        real = _real_seconds()
        if self.clock is not None and now != self.clock[0]:
            self.real += min(max(real - self.clock[1], 0.0), 5.0)
        moved = self.clock is None or now != self.clock[0]
        self.clock = (now, real)
        behind = _behind()
        self._check_frozen(moved, behind, now, real)
        catching_up = behind is not None and behind > BEHIND_MINUTES and behind < self.behind
        self.behind = behind or 0.0
        if catching_up:
            self.seen.clear()
        check = self.minute != int(now) and not catching_up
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

    def _check_frozen(self, moved, behind, now, real):
        if moved or behind is None or behind < 1:
            self.frozen = None
            return
        fr = self.frozen
        if fr is None:
            fr = self.frozen = {'since': real, 'checks': 0, 'busy': {}, 'reset': set()}
        busy = _keeping_busy()
        fr['checks'] += 1
        for oid in busy:
            fr['busy'][oid] = fr['busy'].get(oid, 0) + 1
        if real - fr['since'] < FROZEN_SECONDS or fr['checks'] < FROZEN_CHECKS:
            return
        # whoever is only waiting for their turn gets it and is gone at the next look
        always = [oid for oid in busy if fr['busy'][oid] == fr['checks'] and oid not in fr['reset']]
        if not always:
            game.warn_once('anti_stuck_frozen', '[anti_stuck] the game stands still, but not because of a Sim')
        else:
            obj = busy[always[0]]
            fr['reset'].add(obj.id)
            if getattr(obj, 'is_sim', False):
                sims = {s.sim_id: s for s in game.instanced_sims()}
                sims[obj.sim_id] = obj
                self._reset_and_note(obj, obj.sim_id, tasks(obj), now, sims, 'kept the whole game standing still')
            else:
                self._reset(obj, 'kept the whole game standing still')
        fr.update(since=real, checks=0, busy={})

    def _check(self, sim, sid, now, sims):
        pos = _pos_key(sim)
        vals = readings(sim)
        acts = activity(sim)
        todo = tasks(sim)
        shown = getattr(sim, ANIMATED_ATTR, 0)
        orders = set(t.key for t in todo if t.by_player)
        rec = self.seen.get(sid)
        if (rec is None or now < rec['since'] or pos != rec['pos'] or _went_up(rec['vals'], vals)
                or _went_on(rec['acts'], acts) or orders - rec['orders'] or _in_ww_scene(sim) or _on_timer(sim)
                or (todo and shown != rec['shown'] and not _kept_waiting(sim))):
            self.seen[sid] = {'since': now, 'real': self.real, 'pos': pos, 'vals': vals, 'acts': acts, 'orders': orders,
                              'shown': shown, 'first_shown': shown}
            return
        rec['shown'] = shown
        rec['vals'] = vals
        rec['acts'].update(acts)
        if now - rec['since'] < STUCK_MINUTES or self.real - rec['real'] < MIN_REAL_SECONDS:
            return
        if not todo and shown != rec['first_shown']:
            self._ask_autonomy(sim)
        else:
            self._reset_and_note(sim, sid, todo, now, sims, 'was stuck for {} game minutes'.format(STUCK_MINUTES))
        self.seen.pop(sid, None)

    def _reset_and_note(self, sim, sid, todo, now, sims, why):
        others = {oid: tasks(o) for oid, o in sims.items() if oid != sid and oid not in self.after}
        if self._reset(sim, why):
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

    def _reset(self, sim, why):
        doing = []
        try:
            doing = [game.affordance_name(getattr(si, 'affordance', None)) for si, _r in game.sim_interactions(sim)]
        except Exception:
            pass
        try:
            from objects.object_enums import ResetReason
            sim.reset(ResetReason.RESET_EXPECTED, None, 'SimKit anti-stuck')
            log.info('[anti_stuck] {} {} ({}); reset'.format(
                game.sim_name(sim.sim_info) if hasattr(sim, 'sim_info') else sim, why, ', '.join(doing) or 'doing nothing'))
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
        if not done and not have:
            self._ask_autonomy(sim)

    def _ask_autonomy(self, sim):
        try:
            sim.run_full_autonomy_next_ping()
        except Exception:
            game.warn_once('anti_stuck_autonomy', '[anti_stuck] could not run autonomy')


WATCHER = Watcher()
