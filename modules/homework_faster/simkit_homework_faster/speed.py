"""Finish Homework Faster: while a Sim is doing homework, add extra progress on top of what the game adds.

Homework progress is a statistic on the homework object. Every Sim minute we look at each homework object
a Sim is working on, see how much its progress statistic rose since the last check, and add
(speed - 1) times that amount. At 2x the homework fills twice as fast; at 1x nothing is changed.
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

    def _homework_objects(self, sim):
        """Homework objects this Sim may be working on: the interaction's target, held items, inventory."""
        objs = []
        running = []
        for si, is_running in game.sim_interactions(sim):
            if is_running and is_homework_interaction(si):
                running.append(si)
        if not running:
            return []
        for si in running:
            tgt = getattr(si, 'target', None)
            if is_homework_object(tgt):
                objs.append(tgt)
        for obj in game.carried_objects(sim) + game.inventory_objects(sim):
            if is_homework_object(obj) and obj not in objs:
                objs.append(obj)
        return objs

    def tick(self):
        speed = config.speed()
        if speed <= 1.0:
            self._prev = {}
            return
        extra_factor = speed - 1.0
        seen = {}
        done_objs = set()
        for sim in game.instanced_sims():
            objs = self._homework_objects(sim)
            found_stat = False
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
                    key = (oid, stype)
                    try:
                        val = float(stat.get_value())
                    except Exception:
                        continue
                    prev = self._prev.get(key)
                    if prev is not None and val > prev:
                        try:
                            tr.add_value(stype, (val - prev) * extra_factor)
                            val = float(stat.get_value())
                        except Exception:
                            game.warn_once('hw_add', '[homework_faster] could not add homework progress')
                        lk = ('boost', type(obj).__name__, _stat_type_name(stat))
                        if lk not in self._logged:
                            self._logged.add(lk)
                            log.info('[homework_faster] speeding up {} ({}) at {}x'.format(
                                type(obj).__name__, _stat_type_name(stat), speed))
                    seen[key] = val
            if objs and not found_stat:
                for obj in objs:
                    lk = ('nostat', type(obj).__name__)
                    if lk not in self._logged:
                        self._logged.add(lk)
                        log.info('[homework_faster] no progress statistic found on {}; its statistics: {}'.format(
                            type(obj).__name__, ', '.join(all_stat_names(obj)) or 'none'))
        self._prev = seen


RUNNER = HomeworkFasterRunner()
