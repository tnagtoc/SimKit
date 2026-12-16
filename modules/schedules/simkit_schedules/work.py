"""Career (work block) helpers: work hours, career goals and promotion tasks."""
from simkit_core import game
from simkit_schedules import classify


def careers(sim_info):
    tracker = getattr(sim_info, 'career_tracker', None)
    if tracker is None:
        return []
    try:
        return list(tracker.careers.values())
    except Exception:
        return []


def level_tuning(career):
    lt = getattr(career, 'current_level_tuning', None)
    try:
        if callable(lt):
            lt = lt()
    except Exception:
        return None
    return lt


def work_status(sim_info):
    """(at_work, work_time) across the Sim's careers."""
    at_work = False
    work_time = False
    for career in careers(sim_info):
        try:
            if getattr(career, 'currently_at_work', False):
                at_work = True
            wt = getattr(career, 'is_work_time', False)
            if callable(wt):
                wt = wt()
            if wt:
                work_time = True
        except Exception:
            continue
    return at_work, work_time


def _incomplete_objectives(sim_info, career):
    level = level_tuning(career)
    aspiration = getattr(level, 'aspiration', None)
    objectives = list(getattr(aspiration, 'objectives', ()) or ())
    tracker = getattr(sim_info, 'aspiration_tracker', None)
    out = []
    for obj in objectives:
        done = False
        if tracker is not None:
            try:
                done = bool(tracker.objective_completed(obj))
            except Exception:
                done = False
        if not done:
            out.append(obj)
    return out


def plan_actions(sim_info):
    """Returns (actions, incomplete).
    actions: list of (affordance, 'self' or 'target', object_filter, objective) for unfinished career goals.
    incomplete: True when any career goal of the current level is unfinished."""
    actions = []
    incomplete = False
    for career in careers(sim_info):
        for obj in _incomplete_objectives(sim_info, career):
            incomplete = True
            for aff in getattr(obj, 'super_affordances', ()) or ():
                if aff is not None:
                    actions.append((aff, 'self', None, obj))
            for pa in getattr(obj, 'target_super_affordances', ()) or ():
                aff = getattr(pa, 'affordance', None)
                if aff is not None:
                    actions.append((aff, 'target', getattr(pa, 'object_filter', None), obj))
    return actions, incomplete


def work_needed(sim_info):
    at_work, work_time = work_status(sim_info)
    if at_work or work_time:
        return True
    actions, incomplete = plan_actions(sim_info)
    return bool(actions or incomplete)


def needs_go_to_work(sim_info):
    at_work, work_time = work_status(sim_info)
    return at_work, work_time


def action_label(action):
    aff, kind, _flt, _obj = action
    return '{} [{}]'.format(game.affordance_name(aff), kind)


def is_picker(affordance):
    try:
        for cls in getattr(affordance, '__mro__', ()) or ():
            if 'picker' in getattr(cls, '__name__', '').lower():
                return True
        if 'picker' in (getattr(affordance, '__name__', '') or '').lower():
            return True
    except Exception:
        pass
    return False


def filter_matches(obj_filter, obj):
    if obj_filter is None:
        return True
    for name in ('matches', 'test', 'is_match', 'filter'):
        fn = getattr(obj_filter, name, None)
        if callable(fn):
            try:
                return bool(fn(obj))
            except Exception:
                return True
    return True


def _clean_toddler_rank(toks):
    """Rank of a 'clean the toddler' interaction name (0 = best), or None."""
    t = set(toks)
    if t & {'mess', 'trash', 'dish', 'counter', 'puddle', 'toy', 'room', 'floor', 'litter', 'pet', 'cat', 'dog'}:
        return None
    if 'diaper' in t:
        return 0
    if ('bath' in t or 'bathe' in t or 'bathtub' in t) and (
            'give' in t or 'toddler' in t or 'child' in t or 'baby' in t or 'sponge' in t):
        return 2
    if ('wash' in t or 'clean' in t or 'wipe' in t) and ('toddler' in t or 'child' in t or 'baby' in t):
        return 3
    return None


def find_special_affordances(kind, helper, toddler):
    """Best-effort search for 'put toddler to bed', 'feed toddler' or 'clean toddler' interactions.
    Returns [(affordance, target, priority)] with lower priority first."""
    results = []

    def matches(toks):
        t = set(toks)
        if kind == 'put_to_bed':
            if 'bed' in t and ('put' in t or 'tuck' in t or 'read' in t or 'carry' in t):
                return True
            if 'tuck' in t:
                return True
            if 'put' in t and ('toddler' in t or 'sleep' in t):
                return True
            return False
        if kind == 'feed':
            if 'feed' in t or 'feeding' in t or 'bottle' in t or 'breastfeed' in t:
                return True
            if 'give' in t and ('food' in t or 'meal' in t or 'snack' in t or 'bottle' in t):
                return True
            if 'food' in t and ('toddler' in t or 'infant' in t or 'deliver' in t or 'bring' in t):
                return True
            if 'highchair' in t or ('high' in t and 'chair' in t):
                return True
            return False
        return False

    if kind == 'clean_toddler':
        try:
            for aff in game.object_affordances(toddler, None):
                if is_picker(aff):
                    continue
                r = _clean_toddler_rank(classify.tokens(game.affordance_name(aff)))
                if r is not None:
                    results.append((aff, toddler, r))
        except Exception:
            pass
        try:
            for obj in game.lot_objects():
                for aff in game.object_affordances(obj, None):
                    if is_picker(aff):
                        continue
                    toks = classify.tokens(game.affordance_name(aff))
                    r = _clean_toddler_rank(toks)
                    if r is not None:
                        results.append((aff, obj, r + 10))
        except Exception:
            pass
        results.sort(key=lambda r: r[2])
        return results

    try:
        for aff in game.object_affordances(toddler, None):
            if is_picker(aff):
                continue
            if matches(classify.tokens(game.affordance_name(aff))):
                results.append((aff, toddler, 0))
    except Exception:
        pass
    try:
        for obj in game.lot_objects():
            for aff in game.object_affordances(obj, None):
                if is_picker(aff):
                    continue
                if matches(classify.tokens(game.affordance_name(aff))):
                    results.append((aff, obj, 1))
    except Exception:
        pass
    results.sort(key=lambda r: r[2])
    return results
