"""Stops Sims from doing an activity on their own when the schedule makes it 'required'
(autonomy off), and strictly blocks all autonomous cooking AND quick meals/snacks (e.g. yogurt)
whenever autonomous cooking is off."""
import time
from event_testing.results import TestResult
from interactions.base.super_interaction import SuperInteraction

from simkit_core import game, log
from simkit_schedules import activities, beds, classify, config, schedule
from simkit_core.injector import inject_classmethod

_cache = {}
_logged_food = set()
_logged_blocks = set()
_bed_cache = {}
_patched_early = set()
_MAX_LOG_KEYS = 500


def clear_cache():
    _cache.clear()
    _logged_food.clear()
    _logged_blocks.clear()
    _bed_cache.clear()


def _runner():
    from simkit_schedules.runner import RUNNER
    return RUNNER


def categories(affordance, instance=None):
    """Activity categories of an interaction class (cached).
    NOTE: quick meals / snacks ALWAYS carry 'cook' (so cooking=off blocks them even during eat blocks)."""
    if instance is None:
        cats = _cache.get(affordance)
        if cats is not None:
            return cats
    c = _runner().classifier
    name = game.affordance_name(affordance)
    if activities.chore_of(name) is not None:
        cats = frozenset(('animals',))
        if instance is None:
            _cache[affordance] = cats
        return cats
    if classify.is_noise_interaction(name):
        cats = frozenset()
        if instance is None:
            _cache[affordance] = cats
        return cats

    found = set()
    is_quick = classify.is_quick_meal(affordance, name) or c.matches(name, 'quick')
    is_cook = (is_quick or classify.is_food_recipe(affordance) or classify.is_cook_prep_name(name)
               or c.matches(name, 'cook'))

    # On a live interaction instance, also inspect the actual Recipe being crafted/grabbed!
    if instance is not None and not is_cook:
        if classify.is_quick_meal(instance, name) or classify.is_food_recipe(instance):
            is_cook = True
            is_quick = is_quick or classify.is_quick_meal(instance, name)

    if is_cook:
        found.add('cook')
        if not is_quick:
            found.add('cooking')
    # Only tag pure eating interactions as 'eat'. Do NOT blindly tag cook/quick as 'eat',
    # OR if tagged as both, per-category exemption still enforces 'cook' strictly.
    if is_quick or c.matches(name, 'eat'):
        found.add('eat')

    for cat in ('sleep', 'shower', 'work', 'homework'):
        if c.matches(name, cat):
            found.add(cat)
    if not found:
        if activities.is_exercise(affordance):
            found.add('exercise')
        if activities.is_fun(affordance):
            found.add('recreation')

    cats = frozenset(found)
    if instance is None:
        _cache[affordance] = cats
    return cats


def _categories_on(affordance, target, instance=None):
    """categories(), plus 'cook' for anything a Sim decides to make at a fridge by themselves: other mods name their
    interactions and recipes any way they like."""
    cats = categories(affordance, instance=instance)
    if 'cook' not in cats and target is not None and classify.is_autonomous_cook_start(affordance) \
            and game.is_fridge(getattr(target, 'part_owner', None) or target):
        return cats | {'cook'}
    return cats


def _log_fridge(sim, affordance, target):
    """Once per Sim and interaction: what they were let do at a fridge by themselves, and whether a schedule covers them."""
    owner = getattr(target, 'part_owner', None) or target
    if 'fridge' not in (getattr(getattr(owner, 'definition', None), 'name', '') or '').lower():
        return
    key = (sim.sim_id, game.affordance_name(affordance), 'fridge')
    if key in _logged_food:
        return
    _logged_food.add(key)
    log.info('fridge action allowed: {} [{}] for {} ({})'.format(
        game.affordance_name(affordance), ', '.join(c.__name__ for c in getattr(affordance, '__mro__', ())[1:3]),
        game.sim_name(sim.sim_info),
        'in a schedule' if any(s.enabled for s in _runner().schedules_for(sim)) else 'not in any schedule'))


def _player_cooking_handoff_active(sim, affordance, instance=None):
    """Allow mid-process cooking continuations (chopping, stirring, stove/oven phases, recipe-picker handoff)
    when the player explicitly initiated cooking — NEVER allow autonomous StartCraftingAutonomously,
    GrabSnack, QuickMeal, or CookAutonomously."""
    name = game.affordance_name(affordance)
    if classify.is_autonomous_or_quick_cook_name(name) or classify.is_quick_meal(affordance, name):
        return False
    if classify.is_autonomous_cook_start(affordance):
        return False
    has_cp = instance is not None and getattr(instance, 'crafting_process', None) is not None
    is_cont = has_cp or classify.is_cooking_continuation(affordance, name)
    is_trig = is_cont or classify.is_manual_cook_trigger(affordance, name)
    if not is_trig:
        return False
    runner = _runner()
    # Check if the Sim currently has a player-directed cooking/crafting interaction active/queued
    for si, _running in game.sim_interactions(sim):
        try:
            if game.is_autonomous(si):
                continue
            aff = getattr(si, 'affordance', None)
            if aff is None:
                continue
            if (getattr(si, 'crafting_process', None) is not None
                    or 'cook' in categories(aff, instance=si)
                    or classify.is_manual_cook_trigger(aff)):
                runner.note_player_cook(sim.sim_id)
                return True
        except Exception:
            pass
    # Handoff window: 45 Sim minutes for genuine cooking continuation phases (fridge -> counter -> stove -> oven -> serve),
    # and 3 Sim minutes for StartCrafting right after player picked a recipe in a cooking picker.
    try:
        if is_cont and runner.player_cook_recent(sim.sim_id, window=45):
            return True
        if runner.player_cook_recent(sim.sim_id, window=3):
            return True
    except Exception:
        pass
    return False


def _cat_exempt(sim, cat, affordance, instance=None):
    """Return True ONLY if this specific blocked category `cat` is legitimately exempted."""
    runner = _runner()
    # 1. Active scheduled task matches THIS exact category (e.g. 'eat' exempts 'eat', NEVER 'cook'!)
    active = runner.active_category(sim.sim_id)
    if active == cat:
        return True
    # A cooking block may cook even when cooking on their own is switched off (quick meals stay off)
    if cat == 'cook' and active == 'cooking' and 'cooking' in categories(affordance, instance=instance):
        return True
    # Swimming and the like are both: a block for one of them is enough
    if {cat, active} == {'exercise', 'recreation'} and active in categories(affordance, instance=instance):
        return True
    # 2. Player-directed interaction currently running/queued for THIS exact category
    if cat in ('cook', 'cooking'):
        return _player_cooking_handoff_active(sim, affordance, instance=instance)
    # For 'eat': allow chained generic_consume_food / Food_Eat right after grabbing leftovers/serving
    # (cleared immediately in _end_block when a block ends without carry-over!)
    if cat == 'eat' and classify.is_pure_consume_name(game.affordance_name(affordance)):
        try:
            if runner.eat_grab_recent(sim.sim_id, window=15):
                return True
        except Exception:
            pass
    for si, _running in game.sim_interactions(sim):
        try:
            if not game.is_autonomous(si) and cat in categories(si.affordance, instance=si):
                if cat == 'eat':
                    runner.note_eat_grab(sim.sim_id)
                return True
        except Exception:
            pass
    return False


def _cooking_underway(affordance, context):
    """A next step of cooking that has already started (chop -> stove -> oven -> serve). The game pushes each step
    as a continuation of the one before; refusing it leaves the dish half made with its progress bar stuck.
    Starting to cook on their own is still blocked; only a dish already on the go is finished."""
    try:
        if getattr(context, 'continuation_id', None) is None:
            return False
        return classify.is_cooking_continuation(affordance) and 'cook' in categories(affordance)
    except Exception:
        return False


def _bed_free_cache():
    now = time.time()
    if now - _bed_cache.get('t', 0) < 4.0:
        return _bed_cache.get('v', False)
    val = False
    try:
        for obj in game.lot_objects():
            if not any(game.free_bed_targets(u, sim=None)[0] for u in beds.bed_units(obj)):
                continue
            for aff in game.object_affordances(obj, None):
                if classify.is_bed_sleep_name(game.affordance_name(aff)) and 'sleep' in categories(aff):
                    val = True
                    break
            if val:
                break
    except Exception:
        val = False
    _bed_cache['t'] = now
    _bed_cache['v'] = val
    return val


def block_reason(affordance, sim, instance=None, target=None):
    try:
        from simkit_core import registry
        if not registry.is_module_enabled('schedules'):
            return None
        # Higher-priority modules (e.g. Better Baby Care, priority=100) override schedules cleanly
        if sim is not None and registry.is_sim_claimed(sim.sim_id, min_priority=100, exclude_mod='schedules'):
            return None
    except Exception:
        pass
    runner = _runner()
    aff_name = game.affordance_name(affordance)
    if sim is not None:
        try:
            # Fix: sleep_in_bed ONLY blocks explicit non-bed nap spots (sofa/chair/bathtub/etc.),
            # NEVER sleep_Passive or SleepMixer_Dream!
            if config.settings().get('sleep_in_bed', False):
                if classify.is_non_bed_nap(aff_name) and 'sleep' in categories(affordance, instance=instance) and _bed_free_cache():
                    return 'SimSchedules: prefer sleeping in a bed'
        except Exception:
            pass
        # Fix: During a REQUIRED sleep block, block ALL autonomous non-sleep/non-posture distractions
        # (such as skiing, computer, dancing, TV) so Sims stay in bed / go to bed instead of wandering off!
        try:
            eff_target = target if target is not None else (getattr(instance, 'target', None) if instance is not None else None)
            if runner.in_required_sleep(sim.sim_id):
                cats_req = categories(affordance, instance=instance)
                # Allow urgent toilet relief when bladder is below 15% (< 0.15), AND NEVER cancel an already-started
                # toilet trip (e.g. Toilet_Use_Action) as bladder rises above 15% while the Sim is peeing!
                # Runner immediately resumes forced sleep once they finish using the toilet (if still in window).
                urgent_toilet = False
                if classify.is_toilet_interaction(aff_name):
                    bl = game.motive_percent(sim.sim_info, 'motive_Bladder')
                    if bl is not None and bl < 0.15:
                        urgent_toilet = True
                        if instance is not None:
                            runner.note_toilet_trip(sim.sim_id)
                    elif runner.in_toilet_trip(sim.sim_id) or (instance is not None and (bl is None or bl < 0.90)):
                        urgent_toilet = True
                        if instance is not None:
                            runner.note_toilet_trip(sim.sim_id)
                # Allow feeding a critically hungry (< 15%) infant/toddler even during required sleep.
                urgent_baby = (classify.is_baby_care_interaction(aff_name)
                               and runner.has_critical_hungry_baby(sim, target=eff_target))
                manual_cook = _player_cooking_handoff_active(sim, affordance, instance=instance)
                if (not urgent_toilet and not urgent_baby and not manual_cook and 'sleep' not in cats_req
                        and not classify.is_sleep_internal(aff_name)
                        and not classify.is_posture_or_routing(aff_name)):
                    return 'SimSchedules: required sleep - staying in bed'
            elif runner.in_active_suggest_sleep(sim.sim_id) and classify.is_toilet_interaction(aff_name):
                bl = game.motive_percent(sim.sim_info, 'motive_Bladder')
                if bl is not None and bl < 0.15:
                    if instance is not None:
                        runner.note_toilet_trip(sim.sim_id)
                elif not runner.in_toilet_trip(sim.sim_id) and not (instance is not None and (bl is None or bl < 0.90)):
                    return 'SimSchedules: suggest sleep - staying in bed until bladder < 15%'
            # During ANY forced ('require') block (eat/sleep/shower/homework/work):
            # Sims prioritize their forced activity first and do NOT autonomously preempt it for baby care,
            # EXCEPT when an infant/toddler's Hunger drops below 15% (< 0.15), or this Sim is the assigned
            # helper for a scheduled toddler (already exempted in in_required_task), or player-directed!
            req_task = runner.in_required_task(sim.sim_id)
            if req_task and classify.is_baby_care_interaction(aff_name):
                if not runner.has_critical_hungry_baby(sim, target=eff_target):
                    return 'SimSchedules: finishing required {} before baby care'.format(req_task)
        except Exception:
            pass
    if not runner.any_autonomy_limits or sim is None:
        return None
    scheds = [s for s in runner.schedules_for(sim) if s.enabled]
    if not scheds:
        return None
    cats = _categories_on(affordance, target if target is not None else getattr(instance, 'target', None), instance)
    if not cats:
        return None

    dow, minute = None, None
    try:
        import services
        ts = services.time_service()
        sn = getattr(ts, 'sim_now', None) if ts else None
        if sn is not None:
            dow = int(sn.day())
            minute = int(sn.hour()) * 60 + int(sn.minute())
    except Exception:
        pass

    blocked = {}
    for cat in cats:
        kind = schedule.CATEGORY_KIND.get(cat)
        if kind is None:
            continue
        for sch in scheds:
            if not sch.autonomy_on(kind, dow=dow, minute=minute):
                blocked[cat] = sch
                break
    if not blocked:
        return None

    # CRITICAL FIX: EVERY blocked category must be exempted; otherwise block!
    # E.g. fridge_GrabSnackAutonomously has {'cook', 'eat'}. Even during an 'eat' block,
    # 'cook' is NOT exempted when cooking autonomy is OFF -> strictly BLOCKED!
    unexempted = {cat: sch for cat, sch in blocked.items() if not _cat_exempt(sim, cat, affordance, instance=instance)}
    if not unexempted:
        return None

    if set(unexempted) & {'eat', 'cook'} and runner.in_required_sleep(sim.sim_id):
        return 'SimSchedules: required sleep - staying in bed'
    first_sch = next(iter(unexempted.values()))
    return 'SimSchedules: autonomous {} is turned off by "{}"'.format(
        '/'.join(sorted(unexempted)), first_sch.name if first_sch is not None else '')


def _held_for_someone_else(affordance, target, sim):
    """A shower held for the next Sim in line can't be taken by anyone else on their own."""
    runner = _runner()
    if not runner.showers.lines or target is None or sim is None:
        return False
    obj = getattr(target, 'part_owner', None) or target
    holder = runner.shower_held_for(getattr(obj, 'id', None))
    return holder is not None and holder != sim.sim_id and 'shower' in categories(affordance)


def _check_autonomy(cls, target, context):
    try:
        if context is not None:
            sim = getattr(context, 'sim', None)
            if not game.is_autonomous(context):
                # Record player-initiated cooking (e.g. clicking Fridge -> Cook / Recipe Picker / StartCrafting)
                # so subsequent multi-phase cooking steps (counter -> stove -> oven -> serve) are never blocked!
                if sim is not None and classify.is_manual_cook_trigger(cls):
                    _runner().note_player_cook(sim.sim_id)
                return None
            if _cooking_underway(cls, context):
                return None
            reason = block_reason(cls, sim, target=target)
            if reason:
                try:
                    # Skip logging generic 'required sleep - staying in bed' hits during autonomy sweeps
                    # (Sims 4 evaluates thousands of unrelated objects per Sim while sleeping, which spams disk logs).
                    if sim is not None and 'required sleep' not in reason:
                        if len(_logged_blocks) > _MAX_LOG_KEYS:
                            _logged_blocks.clear()
                        key = (sim.sim_id, game.affordance_name(cls))
                        if key not in _logged_blocks:
                            _logged_blocks.add(key)
                            log.info('blocked {} for {} ({})'.format(
                                game.affordance_name(cls), game.sim_name(sim.sim_info), reason))
                except Exception:
                    pass
                return TestResult(False, reason)
            if _held_for_someone_else(cls, target, sim):
                return TestResult(False, 'SimSchedules: this shower is held for the next Sim in line')
            # Prevent autonomous sharing of an occupied double bed by disallowed pairs (e.g. opposite-sex minors)
            if sim is not None and target is not None and 'sleep' in categories(cls):
                bed = beds.bed_unit(target)
                if bed is not None and classify.is_bed_sleep_name(game.affordance_name(cls)):
                    other_users = [u for u in game.bed_users(bed) if getattr(u, 'sim_id', None) != sim.sim_id]
                    if other_users and any(not game.can_share_bed(sim, u) for u in other_users):
                        return TestResult(False, 'SimSchedules: bed sharing not allowed for this pair')
                    # A bed whose owner only got up for a moment (toilet, food) is still theirs until they are
                    # definitely done sleeping; only a partner who may share it can lie down.
                    runner = _runner()
                    owner_id = runner.bed_owner(getattr(bed, 'id', None))
                    if owner_id is not None and owner_id != sim.sim_id:
                        owner_sim = runner._sim_by_id(owner_id)
                        if owner_sim is None or not game.can_share_bed(sim, owner_sim):
                            return TestResult(False, 'SimSchedules: this bed belongs to another Sim tonight')
    except Exception:
        game.warn_once('autotest', 'autonomy check failed')
    return None


def _ensure_early_block(cls):
    """Wrap subclasses that override _test without calling SuperInteraction._test."""
    if cls in _patched_early:
        return
    _patched_early.add(cls)
    try:
        owner = None
        for c in getattr(cls, '__mro__', ()) or ():
            if c is SuperInteraction or c is object:
                break
            if '_test' in c.__dict__:
                owner = c
                break
        if owner is None or owner is SuperInteraction:
            return
        raw_attr = owner.__dict__.get('_test')
        if not isinstance(raw_attr, classmethod):
            return
        raw = raw_attr.__func__
        if getattr(raw, '_simsched_wrapped', False):
            return

        def wrapper(c, target, context, *args, **kwargs):
            blocked = _check_autonomy(c, target, context)
            if blocked is not None:
                return blocked
            return raw(c, target, context, *args, **kwargs)

        wrapper._simsched_wrapped = True
        owner._test = classmethod(wrapper)
    except Exception:
        pass


@inject_classmethod(SuperInteraction, '_test')
def _test(original, cls, target, context, *args, **kwargs):
    blocked = _check_autonomy(cls, target, context)
    if blocked is not None:
        return blocked
    return original(cls, target, context, *args, **kwargs)


# Also proactively hook StartCraftingAutonomouslySuperInteraction if it overrides _test
try:
    from crafting.crafting_interactions import (
        StartCraftingAutonomouslySuperInteraction,
        StartCraftingOrderAutonomouslySuperInteraction,
    )
    _ensure_early_block(StartCraftingAutonomouslySuperInteraction)
    _ensure_early_block(StartCraftingOrderAutonomouslySuperInteraction)
except Exception:
    pass


def backstop(sims):
    """Second line of defence: cancel any autonomous blocked activity (including quick meals / yogurt,
    and autonomous distractions like skiing during required sleep) that slipped past _test."""
    try:
        from simkit_core import registry
        if not registry.is_module_enabled('schedules'):
            return
    except Exception:
        pass
    runner = _runner()
    if not runner.any_autonomy_limits:
        return
    for sim in sims:
        try:
            from simkit_core import registry
            if registry.is_sim_claimed(sim.sim_id, min_priority=100, exclude_mod='schedules'):
                continue
        except Exception:
            pass
        req_sleep = runner.in_required_sleep(sim.sim_id)
        req_task = runner.in_required_task(sim.sim_id)
        for si, _running in game.sim_interactions(sim):
            aff = getattr(si, 'affordance', None)
            if not aff:
                continue
            if not game.is_autonomous(si):
                if getattr(si, 'crafting_process', None) is not None or classify.is_manual_cook_trigger(aff):
                    runner.note_player_cook(sim.sim_id)
                continue
            if _cooking_underway(aff, getattr(si, 'context', None)):
                continue
            cats = _categories_on(aff, getattr(si, 'target', None), si)
            if not cats:
                _log_fridge(sim, aff, getattr(si, 'target', None))
            if not cats and not req_sleep and not (req_task and classify.is_baby_care_interaction(game.affordance_name(aff))):
                continue
            reason = block_reason(aff, sim, instance=si, target=getattr(si, 'target', None))
            if reason:
                log.info('backstop cancelled {} for {} ({})'.format(
                    game.affordance_name(aff), game.sim_name(sim.sim_info), reason))
                _ensure_early_block(aff)
                game.cancel(si, 'SimSchedules: autonomy disabled')
            elif cats & {'eat', 'cook'}:
                _log_fridge(sim, aff, getattr(si, 'target', None))
                if len(_logged_food) > _MAX_LOG_KEYS:
                    _logged_food.clear()
                key = (sim.sim_id, game.affordance_name(aff))
                if key not in _logged_food:
                    _logged_food.add(key)
                    log.info('food action allowed: {} for {} ({})'.format(
                        game.affordance_name(aff), game.sim_name(sim.sim_info), '/'.join(sorted(cats))))
