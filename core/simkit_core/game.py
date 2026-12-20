"""Shared Sims 4 Python API helpers for all SimKit modules."""
import random

import services
from interactions.context import InteractionContext, QueueInsertStrategy
from interactions.priority import Priority

from simkit_core import log

_warned = set()
_stats = {}
NEED_FULL = 0.8
NEED_LOW = 0.3


def warn_once(key, msg):
    if key not in _warned:
        _warned.add(key)
        log.error(msg)


def sim_name(sim_info):
    return '{} {}'.format(sim_info.first_name, sim_info.last_name).strip()


def age_name(sim_info):
    try:
        age = getattr(sim_info, 'age', None)
        return str(getattr(age, 'name', age) or '').lower()
    except Exception:
        return ''


def in_active_household(sim_info):
    try:
        return sim_info.household_id == services.active_household_id()
    except Exception:
        return False


def instanced_sims():
    try:
        return list(services.sim_info_manager().instanced_sims_gen())
    except Exception:
        warn_once('sims', 'could not list Sims')
        return []


def active_household_infos():
    try:
        hh = services.active_household()
        if hh is None:
            return []
        if hasattr(hh, 'sim_info_gen'):
            return list(hh.sim_info_gen())
        return list(hh)
    except Exception:
        return []


def active_sim():
    try:
        client = services.client_manager().get_first_client()
        if client:
            return client.active_sim
        return None
    except Exception:
        return None


def is_toddler(sim_info):
    try:
        from sims.sim_info_types import Age
        return sim_info.age == Age.TODDLER
    except Exception:
        return False


def is_infant(sim_info):
    try:
        from sims.sim_info_types import Age
        return hasattr(Age, 'INFANT') and sim_info.age == Age.INFANT
    except Exception:
        return False


def is_child(sim_info):
    try:
        from sims.sim_info_types import Age
        return sim_info.age == Age.CHILD
    except Exception:
        return False


def is_teen_or_older(sim_info):
    try:
        from sims.sim_info_types import Age
        return sim_info.age in (Age.TEEN, Age.YOUNGADULT, Age.ADULT, Age.ELDER)
    except Exception:
        return False


def sim_interactions(sim):
    """Yield (si, is_running) for the Sim's running and queued super interactions."""
    try:
        for si in list(sim.si_state):
            yield si, True
    except Exception:
        warn_once('si_state', 'could not read running interactions')
    try:
        for si in list(sim.queue):
            yield si, False
    except Exception:
        warn_once('queue', 'could not read queued interactions')


def affordance_name(affordance):
    return getattr(affordance, '__name__', '') or ''


def is_autonomous(si_or_context):
    ctx = getattr(si_or_context, 'context', si_or_context)
    try:
        return ctx.source == InteractionContext.SOURCE_AUTONOMY
    except Exception:
        return False


_IDLE_POSTURE_HINTS = (
    'sim-stand',
    'sim_stand',
    'stand_passive',
    'seating_sit',
    'generic_sit',
    'sit_passive',
    'generic_kneel',
    'posture_stand',
    'posture_sit',
    'posture_kneel',
    'sim_chat',
    'mixer_social',
    'generic_infant_layonback',
)


def is_idle_or_posture(si):
    """True for background posture / idle / invisible interactions (like sim-stand, seating_Sit, sim_Chat)
    that must NOT make a Sim count as 'busy' or 'following your order'."""
    try:
        if getattr(si, 'visible', True) is False:
            return True
    except Exception:
        pass
    try:
        ctx = getattr(si, 'context', None)
        posture_src = getattr(InteractionContext, 'SOURCE_POSTURE_GRAPH', None)
        if ctx is not None and posture_src is not None and ctx.source == posture_src:
            return True
    except Exception:
        pass
    name = affordance_name(getattr(si, 'affordance', None)).lower()
    if not name:
        return True
    for h in _IDLE_POSTURE_HINTS:
        if h in name:
            return True
    return False


def is_user_directed(si):
    """True ONLY when the player explicitly clicked/ordered this interaction (never sim-stand/posture/autonomy)."""
    if is_idle_or_posture(si):
        return False
    try:
        ud = getattr(si, 'is_user_directed', None)
        if ud is not None:
            return bool(ud() if callable(ud) else ud)
    except Exception:
        pass
    try:
        ctx = getattr(si, 'context', si)
        pie_src = getattr(InteractionContext, 'SOURCE_PIE_MENU', None)
        user_script_src = getattr(InteractionContext, 'SOURCE_SCRIPT_WITH_USER_INTENT', None)
        return ctx.source in (pie_src, user_script_src)
    except Exception:
        return False


def make_context(sim, source=None):
    return InteractionContext(
        sim,
        (source if source is not None else InteractionContext.SOURCE_PIE_MENU),
        Priority.High,
        insert_strategy=QueueInsertStrategy.NEXT,
    )


def _exec_succeeded(res):
    if res is None or res is False:
        return False
    tr = getattr(res, 'test_result', None)
    if tr is not None and not bool(tr):
        return False
    return bool(res)


def push(sim, affordance, target):
    """Test and push an interaction like the player clicked it. Returns True only if actually enqueued."""
    for source in (InteractionContext.SOURCE_PIE_MENU, InteractionContext.SOURCE_SCRIPT):
        context = make_context(sim, source)
        had_aops = False
        try:
            aops = list(affordance.potential_interactions(target, context))
            if aops:
                had_aops = True
                if len(aops) > 1:
                    random.shuffle(aops)
                for aop in aops:
                    try:
                        if not bool(aop.test(context)):
                            continue
                        res = aop.test_and_execute(context)
                        if _exec_succeeded(res):
                            return True
                    except Exception:
                        continue
        except Exception:
            warn_once(('aop', affordance_name(affordance)), 'potential_interactions failed for ' + affordance_name(affordance))
        if not had_aops:
            try:
                res = sim.push_super_affordance(affordance, target, context)
                if _exec_succeeded(res):
                    return True
            except Exception:
                warn_once(('push', affordance_name(affordance)), 'push failed for ' + affordance_name(affordance))
    return False


def lot_objects():
    om = services.object_manager()
    try:
        objs = list(om.valid_objects())
    except Exception:
        objs = list(om.values())
    out = []
    for obj in objs:
        try:
            if getattr(obj, 'is_sim', False):
                continue
            on_lot = getattr(obj, 'is_on_active_lot', None)
            if on_lot is not None and not on_lot():
                continue
            out.append(obj)
        except Exception:
            continue
    return out


def object_inventory(obj):
    inv = getattr(obj, 'inventory_component', None)
    if inv is None:
        return []
    try:
        return list(inv)
    except Exception:
        try:
            return list(inv.visible_storage)
        except Exception:
            return []


def inventory_objects(sim):
    return object_inventory(sim)


def carried_objects(sim):
    """Return objects currently held in the Sim's hands (left/right carry_targets)."""
    out = []
    try:
        ps = getattr(sim, 'posture_state', None)
        if ps is not None:
            for attr in ('left', 'right'):
                ct = getattr(ps, attr, None)
                tgt = getattr(ct, 'target', None) if ct is not None else None
                if tgt is not None and tgt not in out:
                    out.append(tgt)
            for tgt in (getattr(ps, 'carry_targets', None) or ()):
                if tgt is not None and tgt not in out:
                    out.append(tgt)
    except Exception:
        pass
    return out


def object_affordances(obj, context):
    try:
        return list(obj.super_affordances(context))
    except Exception:
        try:
            return list(getattr(obj, '_super_affordances', ()))
        except Exception:
            return []


def in_use(obj):
    try:
        return bool(obj.in_use)
    except Exception:
        return False


def is_minor(sim_info):
    return age_name(sim_info) in ('baby', 'infant', 'toddler', 'child', 'teen')


def is_young_adult_or_older(sim_info):
    return age_name(sim_info) in ('youngadult', 'adult', 'elder')


def sim_gender(sim_info):
    try:
        info = getattr(sim_info, 'sim_info', sim_info)
        g = getattr(info, 'gender', None)
        if g is not None:
            return int(g)
    except Exception:
        pass
    return None


def is_opposite_sex(sim_a, sim_b):
    ga = sim_gender(sim_a)
    gb = sim_gender(sim_b)
    return ga is not None and gb is not None and ga != gb


def is_same_sex(sim_a, sim_b):
    ga = sim_gender(sim_a)
    gb = sim_gender(sim_b)
    return ga is not None and gb is not None and ga == gb


def caregiver_priority(helper_sim, baby_sim):
    """Return caregiver priority for feeding an infant/toddler:
    0 = parent, 1 = relative or designated caregiver, 2 = other household member."""
    if helper_sim is None or baby_sim is None:
        return 2
    try:
        info_h = getattr(helper_sim, 'sim_info', helper_sim)
        info_b = getattr(baby_sim, 'sim_info', baby_sim)
        hid = getattr(info_h, 'sim_id', None)
        bid = getattr(info_b, 'sim_id', None)
        if hid is None or bid is None:
            return 2
        # Check genealogy parents directly when available
        gene = getattr(info_b, 'genealogy', None)
        if gene is not None:
            try:
                parents = list(gene.get_parent_sim_ids_gen())
                if hid in parents:
                    return 0
            except Exception:
                pass
        # Check relationship bits (parent / caregiver / family relative)
        tracker = getattr(info_h, 'relationship_tracker', None)
        if tracker is not None:
            bits = tracker.get_all_bits(bid) or ()
            is_rel = False
            for bit in bits:
                nm = (getattr(bit, '__name__', '') or str(bit)).lower()
                if any(k in nm for k in ('family_son_daughter', 'parent', 'mother', 'father')):
                    return 0
                if any(k in nm for k in ('caregiver', 'caredependent', 'family_', 'grandparent', 'aunt', 'uncle', 'sibling', 'cousin', 'nanny', 'butler')):
                    is_rel = True
            if is_rel:
                return 1
        # Also check from baby's perspective
        btracker = getattr(info_b, 'relationship_tracker', None)
        if btracker is not None:
            bits = btracker.get_all_bits(hid) or ()
            is_rel = False
            for bit in bits:
                nm = (getattr(bit, '__name__', '') or str(bit)).lower()
                if any(k in nm for k in ('parent', 'mother', 'father')):
                    return 0
                if any(k in nm for k in ('caregiver', 'caredependent', 'family_', 'grandparent', 'aunt', 'uncle', 'sibling', 'cousin', 'nanny', 'butler')):
                    is_rel = True
            if is_rel:
                return 1
    except Exception:
        pass
    return 2


def can_share_bed(sim_a, sim_b):
    """Exact double-bed sharing policy:
    - Both YoungAdult+: MUST be romantic partners / spouses.
    - Both Teen or younger (minors): MUST be the same sex (opposite-sex minors NEVER share).
    - Mixed (YoungAdult+ with minor): NEVER share."""
    if sim_a is None or sim_b is None or sim_a is sim_b:
        return False
    info_a = getattr(sim_a, 'sim_info', sim_a)
    info_b = getattr(sim_b, 'sim_info', sim_b)
    if is_young_adult_or_older(info_a) and is_young_adult_or_older(info_b):
        return is_romantic_partner(sim_a, sim_b)
    if is_minor(info_a) and is_minor(info_b):
        return is_same_sex(info_a, info_b)
    return False


def is_romantic_partner(sim_a, sim_b):
    """True if sim_a and sim_b have a romantic/spouse relationship."""
    if sim_a is None or sim_b is None or sim_a is sim_b:
        return False
    try:
        info_a = getattr(sim_a, 'sim_info', sim_a)
        info_b = getattr(sim_b, 'sim_info', sim_b)
        id_a = getattr(info_a, 'sim_id', None)
        id_b = getattr(info_b, 'sim_id', None)
        if id_a is None or id_b is None or id_a == id_b:
            return False
        if not (is_young_adult_or_older(info_a) and is_young_adult_or_older(info_b)):
            return False
        # Spouse check
        if getattr(info_a, 'spouse_sim_id', None) == id_b:
            return True
        tracker = getattr(info_a, 'relationship_tracker', None)
        if tracker is not None:
            bits = tracker.get_all_bits(id_b) or ()
            for bit in bits:
                nm = (getattr(bit, '__name__', '') or str(bit)).lower()
                if any(k in nm for k in ('married', 'engaged', 'significant_other', 'soulmate', 'lover', 'boyfriend', 'girlfriend', 'romantic-')):
                    return True
            try:
                for track in tracker.relationship_tracks_gen(id_b):
                    tn = (getattr(track, '__name__', '') or getattr(type(track), '__name__', '')).lower()
                    if 'romance' in tn and track.get_value() >= 25:
                        return True
            except Exception:
                pass
    except Exception:
        pass
    return False


def bed_users(obj):
    """Return all Sims currently occupying OR heading to use `obj` or ANY of its parts."""
    found = []
    seen = set()

    def _add(u):
        if u is None:
            return
        uid = getattr(u, 'sim_id', id(u))
        if uid not in seen:
            seen.add(uid)
            found.append(u)

    def _collect(target):
        try:
            fn = getattr(target, 'get_users', None)
            if callable(fn):
                try:
                    for u in fn(sims_only=True):
                        _add(u)
                except TypeError:
                    for u in fn():
                        _add(u)
        except Exception:
            pass

    _collect(obj)
    parts = getattr(obj, 'parts', None) or ()
    for p in parts:
        _collect(p)

    # Also count Sims who are lying in this bed (body posture target is the bed or one of its parts) even when
    # no interaction currently reports it, so nobody is ever pushed into a bed someone is sleeping in.
    try:
        for s in instanced_sims():
            if getattr(s, 'sim_id', id(s)) in seen:
                continue
            for tgt in _posture_targets(s):
                owner = getattr(tgt, 'part_owner', None) or tgt
                if tgt is obj or owner is obj or id(tgt) in {id(p) for p in parts}:
                    _add(s)
                    break
    except Exception:
        pass

    # Also check all instanced Sims' active/queued interactions targeting this bed or any of its parts
    # (catches sleepers who were already in bed before the schedule started even when parent obj.in_use is False!)
    obj_id = getattr(obj, 'id', None)
    part_ids = {id(p) for p in parts}
    try:
        for s in instanced_sims():
            if getattr(s, 'sim_id', id(s)) in seen:
                continue
            for si, _is_run in sim_interactions(s):
                tgt = getattr(si, 'target', None)
                if tgt is None:
                    continue
                owner = getattr(tgt, 'part_owner', None) or tgt
                if tgt is obj or owner is obj or id(tgt) in part_ids or (obj_id is not None and getattr(owner, 'id', None) == obj_id):
                    _add(s)
                    break
    except Exception:
        pass
    return found


def _posture_targets(sim):
    out = []
    try:
        ps = getattr(sim, 'posture_state', None)
        body = getattr(ps, 'body', None) if ps is not None else None
        t = getattr(body, 'target', None) if body is not None else None
        if t is not None:
            out.append(t)
    except Exception:
        pass
    try:
        p = getattr(sim, 'posture', None)
        t = getattr(p, 'target', None) if p is not None else None
        if t is not None and all(t is not o for o in out):
            out.append(t)
    except Exception:
        pass
    return out


def part_supports_affordance(part, aff):
    fn = getattr(part, 'supports_affordance', None)
    if callable(fn):
        try:
            return bool(fn(aff))
        except Exception:
            pass
    return True


def free_bed_targets(obj, sim=None, aff=None):
    """Return (targets, is_shared) for a bed/furniture:
    - Completely unoccupied bed (neither obj nor any part in use, and no other sleeper/user) -> ([obj], False)
    - Occupied double bed -> ONLY returns unoccupied parts that support `aff` if `can_share_bed(sim, u)` is True
      for EVERY current sleeper (adult spouses/romantic partners ONLY; NEVER opposite-sex minors or non-partners!)."""
    my_id = getattr(sim, 'sim_id', None) if sim is not None else None
    other_users = [u for u in bed_users(obj) if getattr(u, 'sim_id', None) != my_id]
    parts = getattr(obj, 'parts', None) or ()
    any_part_busy = any(in_use(p) for p in parts)

    if not in_use(obj) and not any_part_busy and not other_users:
        return [obj], False

    # Bed is occupied by someone else: ONLY allow sharing if `can_share_bed` passes for all current users!
    if sim is None or not parts or not other_users:
        return [], False
    try:
        if not all(can_share_bed(sim, u) for u in other_users):
            return [], False
        free_parts = [p for p in parts if not in_use(p) and (aff is None or part_supports_affordance(p, aff))]
        if free_parts:
            return free_parts, True
    except Exception:
        pass
    return [], False


def is_spoiled(obj):
    try:
        sc = getattr(obj, 'state_component', None)
        if sc is None:
            return False
        for state_val in getattr(sc, '_states', {}).values():
            nm = (getattr(state_val, '__name__', '') or str(state_val)).lower()
            if 'spoiled' in nm or 'rotten' in nm:
                return True
    except Exception:
        pass
    return False


def is_fridge(obj):
    try:
        nm = (getattr(getattr(obj, 'definition', None), 'name', '') or getattr(obj, '__class__', type(obj)).__name__ or '').lower()
        if 'fridge' in nm or 'refrigerator' in nm:
            return True
        for aff in object_affordances(obj, None):
            an = affordance_name(aff).lower()
            if 'fridge_grableftovers' in an or 'fridge_cook' in an or 'fridge_open' in an:
                return True
    except Exception:
        pass
    return False


def distance(a, b):
    try:
        return (a.position - b.position).magnitude()
    except Exception:
        return 0.0


def room_id(obj):
    """Return the indoor room ID (> 0) for an object, or None if outdoors/unknown."""
    if obj is None:
        return None
    try:
        import build_buy
        zone_id = services.current_zone_id()
        pos = getattr(obj, 'position', None)
        level = getattr(obj, 'level', None)
        if level is None:
            rs = getattr(obj, 'routing_surface', None)
            level = getattr(rs, 'secondary_id', 0) if rs is not None else 0
        if pos is not None and zone_id:
            rid = build_buy.get_room_id(zone_id, pos, level)
            if rid is not None and rid > 0:
                return rid
    except Exception:
        pass
    return None


def cancel(si, reason, as_user=False):
    """Cancel an interaction. as_user=True cancels it the way the player's X button does
    (used when a normal priority cancel was deferred or refused, e.g. a Sim that keeps sleeping)."""
    try:
        from interactions.interaction_finisher import FinishingType
        ft = getattr(FinishingType, 'USER_CANCEL', None) if as_user else None
        si.cancel(ft if ft is not None else FinishingType.PRIORITY, cancel_reason_msg=reason)
    except Exception:
        warn_once('cancel', 'could not cancel interaction')


def was_user_canceled(si):
    """True if the player cancelled this interaction (X button), even while it is still finishing."""
    try:
        if getattr(si, 'user_canceled', False):
            return True
        fin = getattr(si, '_finisher', None)
        if fin is not None and getattr(fin, 'has_been_user_canceled', False):
            return True
        from interactions.interaction_finisher import FinishingType
        uc = getattr(FinishingType, 'USER_CANCEL', None)
        pending = getattr(fin, '_pending', None) if fin is not None else None
        return uc is not None and bool(pending) and uc in pending
    except Exception:
        return False


def cancel_others(sim, keep, reason):
    keep_ids = set(id(si) for si in keep)
    count = 0
    for si, _running in list(sim_interactions(sim)):
        if id(si) in keep_ids:
            continue
        cancel(si, reason)
        count += 1
    return count


def _stat_type(name):
    if name in _stats:
        return _stats[name]
    result = None
    try:
        import sims4.resources
        mgr = services.get_instance_manager(sims4.resources.Types.STATISTIC)
        for t in mgr.types.values():
            if getattr(t, '__name__', '') == name:
                result = t
                break
    except Exception:
        warn_once('motive_' + name, 'could not find the ' + name + ' motive')
    _stats[name] = result
    return result


def motive_percent(sim_info, motive_name):
    t = _stat_type(motive_name)
    if t is None:
        return None
    try:
        stat = sim_info.commodity_tracker.get_statistic(t)
        if stat is None:
            return None
        value = stat.get_value()
        lo = getattr(stat, 'min_value', 0)
        hi = getattr(stat, 'max_value', 100)
        if hi == lo:
            return 0.0
        return max(0.0, min(1.0, (float(value) - float(lo)) / (float(hi) - float(lo))))
    except Exception:
        warn_once('motive_read_' + motive_name, 'could not read the ' + motive_name + ' motive')
        return None


def need_percent(sim, task):
    try:
        info = sim.sim_info
    except Exception:
        return None
    if task == 'sleep':
        return motive_percent(info, 'motive_Energy')
    if task == 'eat':
        return motive_percent(info, 'motive_Hunger')
    if task == 'shower':
        return motive_percent(info, 'motive_Hygiene')
    return None


def keep_energy_below_full(sim, margin=10):
    t = _stat_type('motive_Energy')
    if t is None:
        return
    try:
        stat = sim.sim_info.commodity_tracker.get_statistic(t)
        if stat is None:
            return
        cap = stat.max_value - margin
        if stat.get_value() > cap:
            stat.set_value(cap)
    except Exception:
        warn_once('energy_set', 'could not adjust Energy')


def career_go_to_work(sim_info):
    tracker = getattr(sim_info, 'career_tracker', None)
    if tracker is None:
        return None
    try:
        careers = list(tracker.careers.values())
    except Exception:
        return None
    for career in careers:
        try:
            if getattr(career, 'currently_at_work', False):
                return True
            is_work_time = getattr(career, 'is_work_time', False)
            if callable(is_work_time):
                is_work_time = is_work_time()
            if not is_work_time:
                continue
            for name in ('push_go_to_work_affordance', 'push_go_to_work'):
                fn = getattr(career, name, None)
                if fn:
                    return bool(fn() is not False)
        except Exception:
            warn_once('career', 'could not send Sim to work')
    return None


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
    import re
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
