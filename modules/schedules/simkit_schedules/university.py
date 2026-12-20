"""University (Discover University) course helpers used by the schedules module."""
import re

import services


def university_courses(sim_info):
    """For a current university student: [(course_tokens, minutes_until_next_lecture, homework_done)] per enrolled course.
    Returns [] for anyone else or if the University pack data is not available."""
    out = []
    dt = getattr(sim_info, 'degree_tracker', None)
    if dt is None:
        return out
    try:
        if not dt.is_current_student():
            return out
        slots = list(dt.get_career_course_slots() or ())
    except Exception:
        return out
    try:
        now = services.time_service().sim_now
    except Exception:
        now = None
    for career in slots:
        try:
            names = [type(career).__name__]
            info = (getattr(dt, 'course_infos', None) or {}).get(getattr(career, 'guid64', None))
            cdata = getattr(info, 'course_data', None) if info is not None else None
            if cdata is not None:
                names.append(getattr(cdata, '__name__', '') or '')
            minutes = None
            try:
                span, start, _end = career.get_next_work_time()
                if span is not None:
                    minutes = span.in_minutes()
                elif start is not None and now is not None:
                    minutes = (start - now).in_minutes()
            except Exception:
                minutes = None
            done = False
            try:
                metrics = career.current_level_tuning.performance_metrics.statistic_metrics
                for metric in metrics:
                    stat_type = getattr(metric, 'statistic', None)
                    if stat_type is None or 'homework' not in (getattr(stat_type, '__name__', '') or '').lower():
                        continue
                    stat = sim_info.get_statistic(stat_type, add=False)
                    if stat is not None and stat.get_value() >= stat.max_value:
                        done = True
            except Exception:
                pass
            toks = set()
            for n in names:
                for t in _name_tokens(n):
                    toks.add(t)
            out.append((toks, minutes, done))
        except Exception:
            continue
    return out


_GENERIC_COURSE_TOKENS = frozenset({
    'univ', 'university', 'uni', 'course', 'courses', 'homework', 'object', 'obj', 'career', 'careers',
    'slot', 'data', 'class', 'classes', 'item', 'book', 'paper', 'study', 'the', 'of', 'and', 'tuning',
})


def _name_tokens(name):
    toks = [t.lower() for t in re.findall('[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\\d+', name or '')]
    return [t for t in toks if t not in _GENERIC_COURSE_TOKENS and len(t) > 1]


def object_course_tokens(obj):
    """Name tokens of an object that may identify which university course it belongs to."""
    names = []
    try:
        names.append(getattr(getattr(obj, 'definition', None), 'name', '') or '')
    except Exception:
        pass
    try:
        names.append(type(obj).__name__)
    except Exception:
        pass
    toks = set()
    for n in names:
        for t in _name_tokens(n):
            toks.add(t)
    return toks
