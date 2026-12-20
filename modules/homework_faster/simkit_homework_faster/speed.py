"""Finish Homework Faster: while a Sim is doing homework, add extra progress on top of what the game adds.

The game keeps homework progress as the homework performance statistic of the Sim's school or university
course (careers/career_base.py: performance_metrics.statistic_metrics), not on the homework object; versions
up to 1.0.3 only looked at the object, which is why they had no effect. Every Sim minute, for each Sim doing
homework, we see how much those statistics rose since the last check and add (speed - 1) times that amount.
Progress statistics on the homework object itself, if a pack has any, are sped up the same way.
At 2x the homework fills twice as fast; at 1x nothing is changed.
"""
import alarms
import date_and_time

from simkit_core import game, log, registry
from simkit_homework_faster import config

MODULE_ID = 'homework_faster'
PROGRESS_WORDS = ('homework', 'progress')


def _name(obj):
    """Lower-case names that identify an object: its tuning class and its definition."""
    out = []
    try:
        out.append(type(obj).__name__)
    except Exception:
        pass
    try:
        d = getattr(obj, 'definition', None)
        n = getattr(d, 'name', None) if d is not None else None
        if n:
            out.append(str(n))
    except Exception:
        pass
    return ' '.join(out).lower()


def is_homework_object(obj):
    return obj is not None and 'homework' in _name(obj)


def is_homework_interaction(si):
    aff = getattr(si, 'affordance', None)
    return 'homework' in game.affordance_name(aff).lower()


def _stat_type_name(stat):
    t = getattr(stat, 'stat_type', None) or type(stat)
    return (getattr(t, '__name__', '') or '').lower()


def _trackers(obj):
    for attr in ('statistic_tracker', 'commodity_tracker'):
        try:
            tr = getattr(obj, attr, None)
        except Exception:
            tr = None
        if tr is not None:
            yield tr


def _tracker_stats(tracker):
    try:
        return list(iter(tracker))
    except Exception:
        pass
    try:
        return list(getattr(tracker, '_statistics', {}).values())
    except Exception:
        return []


def progress_stats(obj):
    """[(tracker, stat)] for the homework progress statistics on this object."""
    out = []
    for tr in _trackers(obj):
        for stat in _tracker_stats(tr):
            if stat is None:
                continue
            n = _stat_type_name(stat)
            if any(w in n for w in PROGRESS_WORDS):
                out.append((tr, stat))
    return out


def all_stat_names(obj):
    names = []
    for tr in _trackers(obj):
        for stat in _tracker_stats(tr):
            if stat is not None:
                names.append(_stat_type_name(stat))
    return names


def _sim_careers(sim_info):
    out = []
    try:
        out.extend(list(sim_info.career_tracker.careers.values()))
    except Exception:
        pass
    try:
        dt = getattr(sim_info, 'degree_tracker', None)
        if dt is not None:
            for c in list(dt.get_career_course_slots() or ()):
                if c not in out:
                    out.append(c)
    except Exception:
        pass
    return out


def sim_homework_stats(sim_info):
    """[(tracker, stat, stat_type)] for the homework statistics of this Sim's school / university courses."""
    out = []
    seen = set()
    for career in _sim_careers(sim_info):
        try:
            metrics = list(career.current_level_tuning.performance_metrics.statistic_metrics)
        except Exception:
            continue
        for metric in metrics:
            stype = getattr(metric, 'statistic', None)
            if stype is None or stype in seen:
                continue
            if 'homework' not in (getattr(stype, '__name__', '') or '').lower():
                continue
            try:
                stat = sim_info.get_statistic(stype, add=False)
                tr = sim_info.get_tracker(stype)
            except Exception:
                continue
            if stat is None or tr is None:
                continue
            seen.add(stype)
            out.append((tr, stat, stype))
    return out


class HomeworkFasterRunner:

    def __init__(self):
        self.alarm = None
        self._prev = {}
        self._logged = set()

    def start(self):
        self.stop()
        if not registry.is_module_enabled(MODULE_ID):
            return
        self.alarm = alarms.add_alarm(self, date_and_time.create_time_span(minutes=1), self._on_alarm, repeating=True)
        log.info('[homework_faster] started')

    def stop(self):
        if self.alarm is not None:
            try:
                alarms.cancel_alarm(self.alarm)
            except Exception:
                pass
            self.alarm = None
        self._prev = {}

    def _on_alarm(self, _handle):
        try:
            self.tick()
        except Exception:
            log.error('[homework_faster] tick failed')

    def _running_homework(self, sim):
        return [si for si, is_running in game.sim_interactions(sim) if is_running and is_homework_interaction(si)]

    def _homework_objects(self, sim, running):
        """Homework objects this Sim may be working on: the interaction's target, held items, inventory."""
        objs = []
        for si in running:
            tgt = getattr(si, 'target', None)
            if is_homework_object(tgt):
                objs.append(tgt)
        for obj in game.carried_objects(sim) + game.inventory_objects(sim):
            if is_homework_object(obj) and obj not in objs:
                objs.append(obj)
        return objs

    def _boost(self, key, tr, stat, stype, extra_factor, seen, what, speed):
        try:
            val = float(stat.get_value())
        except Exception:
            return
        prev = self._prev.get(key)
        if prev is not None and val > prev:
            try:
                tr.add_value(stype, (val - prev) * extra_factor)
                val = float(stat.get_value())
            except Exception:
                game.warn_once('hw_add', '[homework_faster] could not add homework progress')
            sname = (getattr(stype, '__name__', '') or '').lower()
            lk = ('boost', what, sname)
            if lk not in self._logged:
                self._logged.add(lk)
                log.info('[homework_faster] speeding up {} ({}) at {}x'.format(what, sname, speed))
        seen[key] = val

    def tick(self):
        speed = config.speed()
        if speed <= 1.0:
            self._prev = {}
            return
        extra_factor = speed - 1.0
        seen = {}
        done_objs = set()
        for sim in game.instanced_sims():
            running = self._running_homework(sim)
            if not running:
                continue
            found_stat = False
            info = getattr(sim, 'sim_info', None)
            sid = getattr(info, 'sim_id', None) or getattr(sim, 'sim_id', None) or id(sim)
            for tr, stat, stype in sim_homework_stats(info) if info is not None else ():
                found_stat = True
                self._boost(('sim', sid, stype), tr, stat, stype, extra_factor, seen, 'course homework', speed)
            objs = self._homework_objects(sim, running)
            for obj in objs:
                oid = getattr(obj, 'id', None) or id(obj)
                if oid in done_objs:
                    found_stat = True
                    continue
                stats = progress_stats(obj)
                if not stats:
                    continue
                found_stat = True
                done_objs.add(oid)
                for tr, stat in stats:
                    stype = getattr(stat, 'stat_type', None) or type(stat)
                    self._boost((oid, stype), tr, stat, stype, extra_factor, seen, type(obj).__name__, speed)
            if not found_stat:
                lk = ('nostat',) + tuple(sorted(game.affordance_name(getattr(si, 'affordance', None)) for si in running))
                if lk not in self._logged:
                    self._logged.add(lk)
                    log.info('[homework_faster] {} is doing homework ({}) but no homework statistic was found; '
                             'object statistics: {}'.format(game.sim_name(info) if info is not None else '?', ', '.join(lk[1:]),
                                                           '; '.join(', '.join(all_stat_names(o)) for o in objs) or 'none'))
        self._prev = seen


RUNNER = HomeworkFasterRunner()
