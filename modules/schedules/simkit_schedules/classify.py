"""Decides which activity (sleep, shower, eat, cook, quick, ...) an interaction belongs to."""
import re

_token_re = re.compile('[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\\d+')

_SOCIAL_OR_NOISE_PREFIXES = (
    'mixer_socials',
    'mixer_argument',
    'mixer_atwork',
    'situation_butler_autonomous_sabotage',
    'lt:interactions_',
    'basemental_',
    'dumpster_dive',
    'teaset_steeptea',
    'sim_returntolot',
    'npc_choose_to_leave',
)

_QUICK_NAME_HINTS = (
    'grabsnack',
    'grab_snack',
    'quickmeal',
    'quick_meal',
    'grabquick',
    'grab_quick',
    'havequick',
    'have_quick',
    'grablunch',
    'grab_lunch',
    'cooler_grab',
    'minifridge_grab',
    'mini_fridge_grab',
    'lunchbox',
    'sacklunch',
    'sack_lunch',
    'microwave_have',
    'microwave_quick',
    'microwave_startcrafting',
    'yogurt',
    'cereal',
)

_COOK_PREP_HINTS = (
    'ingredient',
    'staging',
    'garnish',
    'marinade',
    'makefood',
    'make_food',
    'cookautonomously',
    'cookgourmet',
    'cookexperimental',
    'cook_spooky',
    'startbaking',
    'wafflemaker_startcrafting',
    'pressurecooker_craft',
    'pizzaoven_craft',
    'standmixer_',
    'stove_cook',
    'stove_saucepot',
    'stove_fryingpan',
    'oven_',
    'grill_cook',
    'grill_startcrafting',
)

_PET_TOKENS = frozenset({'pet', 'pets', 'dog', 'dogs', 'cat', 'cats', 'horse', 'horses', 'cow', 'chicken', 'livestock', 'trough', 'petbowl'})

# Never a Sim's own meal, bath, sleep, ...: feed scattered for chickens offers "call the chickens to eat" to everyone
_ANIMAL_OBJECT_TOKENS = frozenset({'chickens', 'cowplant', 'smalldog'})


def tokens(name):
    return [t.lower() for t in _token_re.findall(name or '')]


def _kw_tokens(kw):
    return tokens(kw.replace('-', ' ').replace('_', ' ')) or [kw.lower()]


def _has_phrase(toks, phrase):
    n = len(phrase)
    for i in range(len(toks) - n + 1):
        if toks[i:i + n] == phrase:
            return True
    joined = ''.join(phrase)
    for i in range(len(toks)):
        acc = ''
        for j in range(i, min(i + 4, len(toks))):
            acc += toks[j]
            if acc == joined:
                return True
            if len(acc) >= len(joined):
                break
    return False


def is_noise_interaction(name):
    """True for socials, work-rabbit-hole mixers, sabotage, third-party non-schedule actions."""
    n = (name or '').lower()
    if not n:
        return True
    for pref in _SOCIAL_OR_NOISE_PREFIXES:
        if n.startswith(pref) or pref in n:
            return True
    if 'discussfood' in n or 'foodfight' in n or 'sabotage' in n:
        return True
    # Caregiving baths for infants/toddlers must never be blocked as the adult's own shower
    if any(k in n for k in ('infantbath', 'infant_bath', 'toddlerbath', 'toddler_bath', 'give_bath', 'givebath')):
        return True
    toks = set(tokens(name))
    if toks & _PET_TOKENS:
        return True
    return False


def is_picker_affordance(affordance):
    try:
        for cls in getattr(affordance, '__mro__', ()) or ():
            if 'picker' in getattr(cls, '__name__', '').lower():
                return True
        if 'picker' in (getattr(affordance, '__name__', '') or '').lower():
            return True
    except Exception:
        pass
    return False


def is_toddler_only_name(name):
    toks = set(tokens(name))
    return 'toddler' in toks or 'infant' in toks or 'baby' in toks


def _iter_recipes(obj_or_cls):
    """Yield Recipe objects attached to an interaction class or running interaction instance."""
    if obj_or_cls is None:
        return
    for attr in ('recipes', 'recipes_to_choose_from', 'recipe_list'):
        vals = getattr(obj_or_cls, attr, None)
        if vals:
            try:
                for r in vals:
                    if r is not None:
                        yield r
            except Exception:
                pass
    single = getattr(obj_or_cls, 'recipe', None)
    if single is not None:
        yield single
    cp = getattr(obj_or_cls, 'crafting_process', None)
    if cp is not None:
        r = getattr(cp, 'recipe', None)
        if r is not None:
            yield r


def _recipe_tags_lower(recipe):
    tags = getattr(recipe, 'recipe_tags', None) or ()
    out = []
    for tg in tags:
        out.append((getattr(tg, '__name__', '') or str(tg)).lower())
    return out


def is_quick_meal_recipe(recipe):
    if recipe is None:
        return False
    rname = (getattr(recipe, '__name__', '') or '').lower()
    if any(k in rname for k in ('quickmeal', 'quick_meal', 'snack', 'yogurt', 'cereal', 'sacklunch', 'microwave')):
        return True
    for tg in _recipe_tags_lower(recipe):
        if any(k in tg for k in ('quickmeal', 'quick_meal', 'snack', 'microwave')):
            return True
    return False


def is_food_recipe_obj(recipe):
    if recipe is None:
        return False
    if is_quick_meal_recipe(recipe):
        return True
    rname = (getattr(recipe, '__name__', '') or '').lower()
    if any(k in rname for k in ('recipe_food', 'food_', 'meal', 'bake', 'baking', 'grill', 'cooking', 'gourmet')):
        return True
    try:
        from crafting.recipe import Recipe
        food_tag = getattr(Recipe, 'RECIPE_FOOD_TAG', None)
        raw_tags = getattr(recipe, 'recipe_tags', None) or ()
        if food_tag is not None and food_tag in raw_tags:
            return True
    except Exception:
        pass
    for tg in _recipe_tags_lower(recipe):
        if any(k in tg for k in ('food', 'cooking', 'baking', 'grill', 'meal', 'snack', 'quick')):
            return True
    return False


def is_quick_meal(affordance, name=None):
    """True when this interaction grabs or makes a quick meal / snack (e.g. yogurt, cereal)."""
    nm = (name if name is not None else getattr(affordance, '__name__', '')) or ''
    if is_noise_interaction(nm):
        return False
    low = nm.lower()
    for hint in _QUICK_NAME_HINTS:
        if hint in low:
            return True
    toks = set(tokens(nm))
    if 'snack' in toks and not (toks & {'pet', 'dog', 'cat', 'horse', 'toddler', 'feed'}):
        return True
    if ('quick' in toks and ('meal' in toks or 'fridge' in toks or 'microwave' in toks or 'cooler' in toks)):
        return True
    try:
        for r in _iter_recipes(affordance):
            if is_quick_meal_recipe(r):
                return True
    except Exception:
        pass
    return False


def is_food_recipe(affordance):
    """True when this interaction crafts/cooks a food or quick-meal recipe."""
    try:
        for r in _iter_recipes(affordance):
            if is_food_recipe_obj(r):
                return True
        if isinstance(affordance, type):
            from crafting.crafting_interactions import StartCraftingMixin
            if issubclass(affordance, StartCraftingMixin):
                nm = (getattr(affordance, '__name__', '') or '').lower()
                if any(w in nm for w in ('fridge', 'stove', 'oven', 'grill', 'microwave', 'cook', 'bake',
                                         'snack', 'quick', 'waffle', 'pressurecooker', 'pizza', 'mixer', 'meal', 'food',
                                         'hotpot', 'hot_pot', 'oden')) \
                        and not any(w in nm for w in ('grabwater', 'grab_water', 'getwater', 'get_water')):
                    return True
    except Exception:
        pass
    return False


_POT_DISH_EAT_TOKENS = frozenset({
    'grab', 'eat', 'consume', 'serving', 'serve', 'leftover', 'leftovers',
    'clean', 'repair', 'upgrade', 'inspect', 'sell', 'buy',
})


def is_pot_dish_cook_name(name):
    """True for making hot pot (火锅) or oden (关东煮) - cooking that does not use the words 'cook'/'bake'.
    Grabbing or eating an already made hot pot / oden is NOT cooking."""
    toks = tokens(name)
    is_pot = 'oden' in toks or 'hotpot' in toks or _has_phrase(toks, ['hot', 'pot'])
    if not is_pot:
        return False
    return not (set(toks) & _POT_DISH_EAT_TOKENS)


def is_cook_prep_name(name):
    """True for cooking/baking/grilling/prep steps (NOT socials or eating ready food)."""
    if is_noise_interaction(name):
        return False
    if is_pot_dish_cook_name(name):
        return True
    n = (name or '').lower()
    if n == 'crafting_resume' or n.startswith('crafting_resume'):
        return True
    for word in _COOK_PREP_HINTS:
        if word in n:
            return True
    if 'prep' in n and any(w in n for w in ('food', 'meal', 'cook', 'ingredient')):
        return True
    return False


def is_autonomous_or_quick_cook_name(name):
    """True for autonomous cooking starts or quick meals/snacks that must NEVER be exempted by manual-cook handoff."""
    low = (name or '').lower()
    return any(w in low for w in (
        'autonomously', 'grabsnack', 'grab_snack', 'quickmeal', 'quick_meal',
        'grabquick', 'grab_quick', 'havequick', 'have_quick', 'grablunch', 'grab_lunch',
        'yogurt', 'cereal', 'butler_make', 'butler_cook',
    ))


def is_autonomous_cook_start(affordance):
    """True for the game's own "decide to cook by myself" interactions (StartCraftingAutonomously and its
    subclasses), whatever their tuning name is (e.g. a hot pot / oden / pizza start without 'autonomously')."""
    try:
        from crafting.crafting_interactions import StartCraftingAutonomouslySuperInteraction
        return isinstance(affordance, type) and issubclass(affordance, StartCraftingAutonomouslySuperInteraction)
    except Exception:
        return False


def is_cooking_continuation(affordance, name=None):
    """True for mid-process cooking steps (chopping, stirring, frying, baking, resuming) rather than autonomous starts."""
    nm = (name if name is not None else getattr(affordance, '__name__', '')) or ''
    low = nm.lower()
    if is_autonomous_or_quick_cook_name(low):
        return False
    if low.startswith('fridge_cook') or low.startswith('fridge_start') or low.startswith('fridge_grab'):
        return False
    if 'startcrafting' in low:
        return False
    try:
        if isinstance(affordance, type):
            from crafting import crafting_interactions as ci
            bases = tuple(
                cls for cls in (
                    getattr(ci, 'CraftingPhaseSuperInteractionMixin', None),
                    getattr(ci, 'CraftingResumeInteraction', None),
                    getattr(ci, 'CraftingInteraction', None),
                )
                if isinstance(cls, type)
            )
            if bases and issubclass(affordance, bases):
                return True
    except Exception:
        pass
    return any(w in low for w in (
        'staging', 'stir', 'chop', 'mix', 'simmer', 'crafting_resume',
        'counter_makefood', 'counter_make_food', 'makefood', 'make_food',
        'stove_', 'oven_', 'grill_', 'cuttingboard', 'mixingbowl',
        'wafflemaker', 'pressurecooker', 'pizzaoven', 'standmixer',
        'cook', 'bake', 'fry', 'boil', 'roast', 'prep', 'garnish', 'marinade', 'ingredient',
    ))


def is_manual_cook_trigger(affordance, name=None):
    """True when the player clicks a cooking picker, StartCrafting, or cooking phase interaction."""
    nm = (name if name is not None else getattr(affordance, '__name__', '')) or ''
    low = nm.lower()
    if not low or is_autonomous_or_quick_cook_name(low) or is_noise_interaction(nm):
        return False
    if is_cooking_continuation(affordance, nm) or is_food_recipe(affordance) or is_cook_prep_name(nm):
        return True
    if any(w in low for w in ('cook', 'bake', 'grill', 'startcrafting', 'recipe', 'makefood', 'make_food', 'preparefood', 'prepare_food')):
        return True
    return False


def is_bed_sleep_name(name):
    toks = set(tokens(name))
    return 'bed' in toks


def is_baby_care_interaction(name):
    """True for autonomous baby/infant/toddler care (feeding, checking, highchair, diapers, etc.)
    so Sims in a forced ('require') block finish their own forced task first unless baby Hunger < 15%."""
    low = (name or '').lower()
    if not low or 'putdown' in low or 'put_down' in low:
        return False
    return any(k in low for k in (
        'baby_feed', 'babyfeed', 'feed_baby', 'feedbaby', 'bassinet_feed',
        'infant_feed', 'infantfeed', 'feed_infant', 'feedinfant',
        'toddler_feed', 'toddlerfeed', 'feed_toddler', 'feedtoddler',
        'infant_check', 'checkoninfant', 'check_on_infant', 'checkontoddler', 'check_on_toddler',
        'highchair', 'high_chair', 'bottlefeed', 'bottle_feed', 'breastfeed', 'breast_feed',
        'givefood_toddler', 'toddler_givefood', 'pickupsim_infant', 'pickupsim_toddler',
        'infant_change', 'toddler_change', 'diaper', 'infantbath', 'toddlerbath',
    ))


def is_toilet_interaction(name):
    """True for bladder-relief interactions (toilet/potty/urinal/pee) so forced tasks pause briefly
    while the Sim uses the toilet and then immediately resume instead of fighting in an endless cancel loop."""
    low = (name or '').lower()
    if not low or 'clean' in low or 'repair' in low or 'upgrade' in low or 'unclog' in low or 'prank' in low:
        return False
    return any(k in low for k in ('toilet', 'urinal', 'potty', 'pee', 'bladder'))


def is_sleep_internal(name):
    """True for internal sleep mixers/postures (sleep_Passive, SleepMixer_Dream, etc.) that MUST NOT be blocked by sleep_in_bed."""
    low = (name or '').lower()
    return any(w in low for w in ('sleep_passive', 'sleepmixer', 'dream', 'presleep', 'pre_sleep', 'bed_posture', 'posture_bed'))


def is_non_bed_nap(name):
    """True ONLY for explicit non-bed nap/sleep spots (sofa, chair, bathtub, dumpster, hot springs, etc.)."""
    if is_sleep_internal(name) or is_bed_sleep_name(name):
        return False
    low = (name or '').lower()
    return any(w in low for w in ('sofa', 'couch', 'chair', 'bench', 'bathtub', 'dumpster',
                                  'hotsprings', 'lounger', 'tent', 'bush', 'fairyhome', 'floor', 'ground'))


def is_posture_or_routing(name):
    """True for internal Sims 4 posture/routing/stand/putdown/sleep transitions that must stay allowed during required sleep."""
    low = (name or '').lower()
    if not low:
        return True
    if is_toilet_interaction(low):
        return False
    if low == 'stand' or any(w in low for w in (
        'sim-stand', 'sim_stand', 'posture_stand', 'stand_passive', 'stand_active',
        'posture', 'gohere', 'go_here', 'terrain-go', 'route',
        'carry_hold', 'putdown', 'put_down', 'idle', 'wakeup', 'wake_up', 'getout', 'get_out',
        'sleep', 'bed', 'seating_sit', 'sim_sit', 'sit_passive', 'sit_active', 'posture_sit',
        'elevator', 'stair', 'portal', 'door', 'ladder',
    )):
        return True
    return False


def is_leftovers_name(name):
    low = (name or '').lower()
    return 'leftover' in low


def is_pure_consume_name(name):
    """True for actual food consumption interactions (NOT grabbing snacks/leftovers from fridge)."""
    low = (name or '').lower()
    if not low or 'snack' in low or 'quick' in low or 'fridge' in low or 'grab' in low:
        return False
    return any(w in low for w in ('generic_consume_food', 'consume_food', 'food_eat', 'eat_active', 'eat_passive', 'eat_lastbite'))


class Classifier:

    def __init__(self, keywords):
        self.kw = {cat: [_kw_tokens(k) for k in words] for cat, words in keywords.items() if cat != 'exclude'}
        self.exclude = [_kw_tokens(k) for k in keywords.get('exclude', [])]
        self._cache = {}

    def rank(self, name, category):
        """Preference rank (0 = best) of this interaction name for the category, or None."""
        key = (name, category)
        if key in self._cache:
            return self._cache[key]
        result = None
        if not is_noise_interaction(name):
            toks = tokens(name)
            if not (_ANIMAL_OBJECT_TOKENS & set(toks)) and not any(_has_phrase(toks, ex) for ex in self.exclude):
                if category == 'eat':
                    if (is_quick_meal(None, name) or is_cook_prep_name(name)
                            or any(_has_phrase(toks, k) for k in self.kw.get('cook', []))
                            or any(_has_phrase(toks, k) for k in self.kw.get('quick', []))):
                        result = None
                    else:
                        for i, phrase in enumerate(self.kw.get('eat', [])):
                            if _has_phrase(toks, phrase):
                                result = i
                                break
                else:
                    for i, phrase in enumerate(self.kw.get(category, [])):
                        if _has_phrase(toks, phrase):
                            result = i
                            break
        self._cache[key] = result
        return result

    def matches(self, name, category):
        return self.rank(name, category) is not None
