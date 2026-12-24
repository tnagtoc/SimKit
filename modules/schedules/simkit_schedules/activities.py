"""Cooking, recreation, animal care and exercise: what counts as doing them, and how to start them.

They follow the same rules as the older activities (runner.py does the common part):
  * 'require': other things are stopped, an interruption is resumed, the activity ends with the block, and Sims do not
    do it on their own at other times;
  * 'suggest': the Sim finishes what they are doing first and skips it when there is no need for it.
"""
import services

from simkit_core import game, log
from simkit_schedules import classify

TASKS = ('cooking', 'recreation', 'animals', 'exercise')
NEED_FULL = 0.8
NEED_MAX = 0.98
# After a cooking (or climbing) step ends, wait this many ticks for the next step.
NEXT_STEP_WAIT = 4
# Looking for something fun (or a workout) again after nothing was found (ticks).
FUN_RETRY = 8
MAX_CHORE_TRIES = 3
TOO_YOUNG = {
    'cooking': ('baby', 'infant', 'toddler'),
    'recreation': ('baby', 'infant'),
    'animals': ('baby', 'infant', 'toddler'),
    'exercise': ('baby', 'infant', 'toddler'),
}

# ---------------------------------------------------------------- cooking

# The game's "cook by yourself" starts: they pick a recipe the Sim can make and is allowed to eat.
_NOT_A_MEAL = ('snack', 'drink', 'water', 'lunch', 'cookies', 'cake', 'dessert', 'bak', 'party', 'butler', 'mindcontrol',
               'mind_control', 'spooky', 'costume', 'experimental', 'livestock', 'pet', 'situation', 'venue')


def cook_start_rank(aff, family):
    """0 = best, None = not a way to start a meal."""
    if not classify.is_autonomous_cook_start(aff):
        return None
    low = game.affordance_name(aff).lower()
    if any(w in low for w in _NOT_A_MEAL):
        return None
    if 'fridge' in low and 'cook' in low:
        if 'group' in low:
            return 0 if family else 2
        return 3 if 'gourmet' in low else 1
    if 'grill' in low:
        return 4
    return None


def _household_eaters():
    n = 0
    for sim in game.instanced_sims():
        if game.in_active_household(sim.sim_info) and game.age_name(sim.sim_info) not in ('baby', 'infant'):
            n += 1
    return n


def _own_unfinished_dish(sim, obj):
    try:
        comp = getattr(obj, 'crafting_component', None)
        process = obj.get_crafting_process() if comp is not None else None
        if process is None or process.is_complete:
            return False
        return process.crafter_sim_id == sim.sim_id and classify.is_food_recipe_obj(process.recipe)
    except Exception:
        return False


def cook_candidates(sim):
    """[(rank, obj, aff)]: a dish this Sim left half made comes first, then a new meal."""
    family = _household_eaters() > 1
    out = []
    for obj in game.lot_objects():
        unfinished = _own_unfinished_dish(sim, obj)
        for aff in game.object_affordances(obj, None):
            if unfinished and 'crafting_resume' in game.affordance_name(aff).lower():
                out.append((-1, obj, aff))
                continue
            r = cook_start_rank(aff, family)
            if r is not None:
                out.append((r, obj, aff))
    out.sort(key=lambda c: (c[0], game.distance(sim, c[1])))
    return out


def is_cooking_si(si):
    """A step of making a meal (not a quick meal or snack)."""
    from simkit_schedules import autonomy_block
    aff = getattr(si, 'affordance', None)
    if aff is None:
        return False
    cats = autonomy_block.categories(aff)
    if 'cooking' in cats:
        return True
    if cats:
        return False
    try:
        process = getattr(si, 'crafting_process', None) or getattr(si, 'process', None)
        recipe = getattr(process, 'recipe', None)
    except Exception:
        return False
    return recipe is not None and classify.is_food_recipe_obj(recipe) and not classify.is_quick_meal_recipe(recipe)


# ------------------------------------------------------------- recreation

def is_fun(aff):
    """True for things done with an object that raise Fun (never conversations)."""
    fun = game._stat_type('motive_Fun')
    if fun is None:
        return False
    name = game.affordance_name(aff)
    if (classify.is_baby_care_interaction(name) or classify.is_toilet_interaction(name)
            or classify.is_posture_or_routing(name)):
        return False
    try:
        if getattr(aff, 'is_social', False) or not getattr(aff, 'is_super', True):
            return False
        return fun in (getattr(aff, 'commodity_flags', None) or ())
    except Exception:
        return False


def fun_percent(sim):
    return game.motive_percent(sim.sim_info, 'motive_Fun')


def push_fun(sim, skipped):
    fun = game._stat_type('motive_Fun')
    return push_best(sim, skipped, 'recreation', commodity_list=[fun]) if fun is not None else None


def push_best(sim, skipped, task, **wanted):
    """Let the game's own autonomy choose the best thing on the lot for this Sim, and start it.
    Returns the interaction, or None."""
    from autonomy.autonomy_modes import FullAutonomy
    from autonomy.autonomy_request import AutonomyRequest
    from interactions.aop import AffordanceObjectPair
    from interactions.context import InteractionContext
    request = AutonomyRequest(
        sim, autonomy_mode=FullAutonomy,
        object_list=game.lot_objects() + game.inventory_objects(sim) + [sim],
        skipped_affordance_list=list(skipped) or None,
        context=game.make_context(sim, InteractionContext.SOURCE_AUTONOMY),
        autonomy_mode_label_override='SimKitSchedules', **wanted)
    si = services.autonomy_service().find_best_action(request)
    if si is None:
        return None
    if not matches(task, si.affordance):
        skipped.add(si.affordance)
        return None
    if not AffordanceObjectPair.execute_interaction(si):
        skipped.add(si.affordance)
        return None
    return si


# --------------------------------------------------------------- exercise

# What the game itself marks as exercise: treadmill, weights, punching bag, climbing wall, push-ups, yoga, swimming.
_EXERCISE_COMMODITIES = ('StaticCommodity_Excercise', 'staticCommodity_Wellness_PracticeYoga', 'staticCommodity_Swim')
# The same things under the names used when the player starts them, or as a later step of them.
_EXERCISE_NAMES = ('climbingwall_climb', 'yoga_routine', 'yoga_practice', 'tv_watch_workout', 'jogoff', 'goforjog')
_EXERCISE_EXACT = ('pool-swim', 'ocean-swim_swimaround')
_commodities = {}


def exercise_commodities():
    if not _commodities:
        try:
            import sims4.resources
            manager = services.get_instance_manager(sims4.resources.Types.STATIC_COMMODITY)
            for t in manager.types.values():
                if getattr(t, '__name__', '') in _EXERCISE_COMMODITIES:
                    _commodities[t.__name__] = t
        except Exception:
            game.warn_once('exercise', 'could not find the exercise commodities')
    return list(_commodities.values())


def is_exercise(aff):
    low = game.affordance_name(aff).lower()
    try:
        if getattr(aff, 'is_social', False) or not getattr(aff, 'is_super', True):
            return False
        if low in _EXERCISE_EXACT or any(n in low for n in _EXERCISE_NAMES):
            return True
        flags = getattr(aff, 'commodity_flags', None) or ()
        return any(c in flags for c in exercise_commodities())
    except Exception:
        return False


def push_exercise(sim, skipped):
    wanted = exercise_commodities()
    return push_best(sim, skipped, 'exercise', static_commodity_list=wanted) if wanted else None


# ------------------------------------------------------------ animal care

# chore -> what its interaction names contain, best first
CHORES = (
    ('bowl', ('petbowl_fillbowl_fromdropbowl', 'petbowl_fillbowl_callpets', 'petbowl_fillall')),
    ('shed_clean', ('livestockpen_inside_cleanshed',)),
    ('shed_feed', ('livestockpen_inside_refillfeed',)),
    ('coop_clean', ('empty_trash_animalobject_home_coop',)),
    ('coop_feed', ('chickens_coop_feedchickens',)),
    ('insects', ('insectfarm_feed',)),
)
_NOT_A_CHORE = ('cheat', 'debug', 'compost')


def chore_of(name):
    """(chore, rank) of an interaction name, or None."""
    low = (name or '').lower()
    if any(w in low for w in _NOT_A_CHORE):
        return None
    for chore, hints in CHORES:
        for rank, hint in enumerate(hints):
            if hint in low:
                return chore, rank
    return None


def _state_names(obj):
    try:
        comp = getattr(obj, 'state_component', None)
        return {(getattr(v, '__name__', '') or '').lower() for v in comp.values()} if comp is not None else set()
    except Exception:
        return set()


def _has_cat_or_dog():
    for info in game.active_household_infos():
        species = str(getattr(getattr(info, 'species', None), 'name', '') or '').lower()
        if 'cat' in species or 'dog' in species:
            return True
    return False


def _has_animals(obj):
    try:
        n = services.animal_service().get_current_occupancy(obj.id)
        return n is None or n > 0
    except Exception:
        return True


def _allowed(sim, aff, obj):
    """The game's own check: full bowls and troughs, a clean shed, insects that are not hungry, ... are refused."""
    try:
        context = game.make_context(sim)
        return any(bool(aop.test(context)) for aop in aff.potential_interactions(obj, context))
    except Exception:
        return False


def chore_needed(chore, obj, fed_since_start):
    if chore == 'bowl':
        return _has_cat_or_dog()
    if chore == 'shed_feed':
        return _has_animals(obj)
    if chore in ('shed_clean', 'coop_clean'):
        # The game already allows cleaning when it is only a little used; clean it only once it is really dirty.
        return bool(_state_names(obj) & {'dirty_dirty', 'dirty_verydirty', 'dirtystate_dirty'})
    if chore == 'coop_feed':
        return not fed_since_start and not any('completed_autofeed' in n for n in _state_names(obj))
    return True


def chores_to_do(sim, fed_since_start):
    """[(chore key, obj, [affordances])] that need doing now, nearest first within each kind."""
    order = {c: i for i, (c, _h) in enumerate(CHORES)}
    found = []
    for obj in game.lot_objects():
        by_chore = {}
        for aff in game.object_affordances(obj, None):
            c = chore_of(game.affordance_name(aff))
            if c is not None:
                by_chore.setdefault(c[0], []).append((c[1], game.affordance_name(aff), aff))
        for chore, affs in by_chore.items():
            if not chore_needed(chore, obj, fed_since_start(obj.id)):
                continue
            affs.sort(key=lambda a: (a[0], a[1]))
            ok = [a[2] for a in affs if _allowed(sim, a[2], obj)]
            if ok:
                found.append((order[chore], game.distance(sim, obj), (obj.id, chore), obj, ok))
    found.sort(key=lambda f: (f[0], f[1], f[2]))
    return [(f[2], f[3], f[4]) for f in found]


# --------------------------------------------------- driving them (called by the runner while the Sim is idle)

def matches(task, aff):
    from simkit_schedules import autonomy_block
    if task == 'animals':
        return chore_of(game.affordance_name(aff)) is not None
    return task in autonomy_block.categories(aff)


def interrupted(st):
    if st.si is None or not getattr(st.si, 'has_been_canceled', False):
        return False
    # The game ends a workout this way when the Sim is hurt or almost starving: do not send them back to it.
    return not (st.task == 'exercise' and 'CONDITIONAL_EXIT' in str(getattr(st.si, 'finishing_type', '')))


def on_running(runner, sim, st):
    """Recreation ends once Fun is full; the other two end by themselves."""
    if st.task == 'animals':
        # Chickens have no "already fed" state in the game: remember it, so they are fed once per block.
        for si in runner._task_sis(sim, st)[0]:
            c = chore_of(game.affordance_name(si.affordance))
            target = getattr(si, 'target', None)
            owner = getattr(target, 'part_owner', None) or target
            if c is not None and c[0] == 'coop_feed' and owner is not None:
                runner._fed_tick[owner.id] = runner._tick_no
        return
    if st.task != 'recreation':
        return
    running, queued = runner._task_sis(sim, st)
    if running:
        st.attempts = 0
    pct = fun_percent(sim)
    if pct is None or pct < NEED_MAX:
        return
    for si in running + queued:
        if runner._is_pushed(si):
            game.cancel(si, 'SimSchedules: Fun is full')
    st.status, st.note = 'done', ''


def handle_idle(runner, sim, st, was_active, give_up):
    if game.age_name(sim.sim_info) in TOO_YOUNG[st.task]:
        st.status, st.note = 'skipped', 'too young'
        return
    past_window = runner._is_carry_key(st.key) and st.mode == 'require'
    if was_active and st.status == 'queued':
        # It was refused or dropped before it started.
        st.attempts += 1
        if st.last_cand_key is not None:
            st.failed_cands.add(st.last_cand_key)
        st.status = 'pending'
        was_active = False
    if st.attempts >= give_up:
        st.status = 'gave_up'
        log.info('gave up on {} for {}'.format(st.task, game.sim_name(sim.sim_info)))
        return
    if st.task == 'cooking':
        return _cooking_idle(runner, sim, st, was_active, past_window)
    if st.task == 'exercise':
        return _exercise_idle(runner, sim, st, was_active, past_window)
    if past_window:
        st.status, st.note = 'done', ''
        return
    if st.task == 'recreation':
        return _recreation_idle(runner, sim, st, was_active)
    return _animals_idle(runner, sim, st, was_active)


def _after_step(runner, st, was_active, past_window):
    """Done once per block: a step ended and no next one came. Returns True when there is nothing to start now."""
    tick = runner._tick_no
    if was_active:
        if interrupted(st) and st.mode == 'require' and not past_window:
            st.status, st.note, st.si = 'pending', 'resuming interrupted ' + st.task, None
            return True
        st.step_wait_until = tick + NEXT_STEP_WAIT
        st.cooked = True
        st.status, st.note = 'pending', ''
        return True
    if st.cooked:
        if tick >= st.step_wait_until:
            st.status, st.note = 'done', ''
        return True
    if past_window:
        st.status, st.note = 'done', ''
        return True
    return False


def _cooking_idle(runner, sim, st, was_active, past_window):
    if _after_step(runner, st, was_active, past_window):
        return
    cands = cook_candidates(sim)
    if not cands:
        st.status, st.note = ('skipped' if st.mode == 'suggest' else 'waiting'), 'nothing to cook with'
        return
    if runner._block_others(sim, st):
        return
    for _rank, obj, aff in cands:
        key = (getattr(obj, 'id', None), aff)
        if key in st.failed_cands:
            continue
        if runner._push(sim, aff, obj):
            _started(st, sim, key, aff)
            return
        st.failed_cands.add(key)
    _refused(st)


def _recreation_idle(runner, sim, st, was_active):
    pct = fun_percent(sim)
    if pct is not None and pct >= (NEED_FULL if st.mode == 'suggest' else NEED_MAX):
        st.status, st.note = ('done', '') if st.had_fun or was_active else ('skipped', 'not bored')
        return
    if was_active:
        st.had_fun = True
        st.status, st.si = 'pending', None
    _start_best(runner, sim, st, push_fun, 'nothing fun to do')


def _exercise_idle(runner, sim, st, was_active, past_window):
    """One workout per block: the game ends it after a good workout or when the Sim is worn out."""
    if not _after_step(runner, st, was_active, past_window):
        _start_best(runner, sim, st, push_exercise, 'nothing to exercise on')


def _start_best(runner, sim, st, push, nothing_note):
    # One search per tick for the whole household: the game scores everything on the lot for it.
    if runner._tick_no < st.step_wait_until or runner._fun_tick == runner._tick_no:
        st.status = 'waiting'
        return
    if runner._block_others(sim, st):
        return
    runner._fun_tick = runner._tick_no
    skipped = {k[1] for k in st.failed_cands}
    before = set(skipped)
    si = None
    try:
        si = push(sim, skipped)
    except Exception:
        log.error('looking for something to do failed')
    for aff in skipped - before:
        st.failed_cands.add((None, aff))
    if si is None and skipped != before:
        st.status = 'waiting'
        return
    if si is None:
        # Not forever: each search in a mandatory block stops what the Sim is doing meanwhile.
        st.attempts += 1
        st.step_wait_until = runner._tick_no + FUN_RETRY
        st.status, st.note = 'waiting', nothing_note
        return
    runner._mark_pushed(si)
    _started(st, sim, (None, si.affordance), si.affordance)


def _animals_idle(runner, sim, st, was_active):
    if was_active:
        st.did_chore = True
        st.status = 'pending'
    st.chore = None
    todo = chores_to_do(sim, lambda oid: runner._fed_tick.get(oid, -1) >= st.begin_tick)
    todo = [c for c in todo if st.chore_tries.get(c[0], 0) < MAX_CHORE_TRIES]
    if not todo:
        st.status, st.note = ('done', '') if st.did_chore else ('skipped', 'no animal needs care')
        return
    free = [c for c in todo if not _taken(runner, sim, c)]
    if not free:
        # Someone else is on it. Nothing to stand and wait for, but look again in case they do not finish it.
        st.status, st.note = 'waiting', 'someone else is taking care of it'
        return
    if runner._block_others(sim, st):
        return
    for key, obj, affs in free:
        st.chore_tries[key] = st.chore_tries.get(key, 0) + 1
        for aff in affs:
            if runner._push(sim, aff, obj):
                st.chore = key
                _started(st, sim, None, aff)
                return
    _refused(st)


def _taken(runner, sim, chore):
    """Each chore is done by one Sim at a time."""
    key, obj, _affs = chore
    for sid, other in runner.states.items():
        if sid != sim.sim_id and other.task == 'animals' and other.chore == key and other.status in ('queued', 'running'):
            return True
    for other_sim in game.instanced_sims():
        if other_sim.sim_id == sim.sim_id:
            continue
        for si, _r in game.sim_interactions(other_sim):
            target = getattr(si, 'target', None)
            owner = getattr(target, 'part_owner', None) or target
            if owner is obj:
                c = chore_of(game.affordance_name(getattr(si, 'affordance', None)))
                if c is not None and c[0] == key[1]:
                    return True
    return False


def _started(st, sim, key, aff):
    st.status, st.note, st.si = 'queued', '', None
    st.last_cand_key = key
    st.extra_affs.add(aff)
    log.info('pushed {}: {} for {}'.format(st.task, game.affordance_name(aff), game.sim_name(sim.sim_info)))


def _refused(st):
    st.attempts += 1
    st.failed_cands.clear()
    st.status, st.note = 'pending', 'the game refused every option it tried'
