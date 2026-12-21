"""SimKit Module: Better Baby & Toddler Care (更好的婴幼儿照顾).

Driven directly by each infant/toddler's own needs:
- Triggers whenever any motive drops below 20% (configurable) or dirty diaper is detected.
- Claims the assigned caregiver via simkit_core.registry with priority=100 (STRICTLY higher than Schedules).
- If the baby/toddler pooped/has a dirty diaper: changes diaper first; if Hygiene is still < 50% afterwards,
  automatically follows up with a bath!
- When feeding an infant/toddler who can eat baby food and a usable highchair exists on the lot:
  50% chance (configurable) to guide them to try baby food in the highchair!
"""
import random
import re
import time

import alarms
import date_and_time

from simkit_core import game, log, registry
from simkit_baby_care import config

MODULE_ID = 'baby_care'
CLAIM_PRIORITY = 100  # Higher than Schedules (50)
MAX_ATTEMPTS = 5
COOLDOWN_TICKS = 8
MISSES_BEFORE_SKIP = 2   # care for a need failed this many times in a row -> set it aside ...
SKIP_TICKS = 10          # ... for this many checks (doubling each time it fails again, up to MAX_SKIP_TICKS)
MAX_SKIP_TICKS = 60
LOT_CACHE_SECONDS = 3.0  # the lot's objects and their interactions are read at most once per this many seconds

_lot_cache = {'t': -1.0, 'items': []}


def lot_affordances():
    """[(obj, [affordances])] for every lot object, read once and reused for a few seconds: scanning a big lot's
    objects and interactions for every need of every baby on every check was heavy enough to stutter the game."""
    now = time.time()
    if 0 <= now - _lot_cache['t'] < LOT_CACHE_SECONDS:
        return _lot_cache['items']
    items = []
    for obj in game.lot_objects():
        try:
            items.append((obj, list(game.object_affordances(obj, None))))
        except Exception:
            continue
    _lot_cache['t'] = now
    _lot_cache['items'] = items
    return items


def in_bed(baby):
    """True while the infant/toddler lies in a crib or bed (asleep there): energy stays low while they sleep, so
    'put to bed' or play would only be refused again and again. A toddler passed out on the floor is NOT in bed."""
    asleep = False
    for si, running in game.sim_interactions(baby):
        nm = game.affordance_name(getattr(si, 'affordance', None)).lower()
        if running and ('sleep' in nm or 'nap' in nm):
            asleep = True
            break
    if not asleep:
        return False
    for tgt in game._posture_targets(baby):
        owner = getattr(tgt, 'part_owner', None) or tgt
        n = _norm_name(getattr(getattr(owner, 'definition', None), 'name', '') or type(owner).__name__)
        if any(w in n for w in ('crib', 'bed', 'bassinet', 'cradle')):
            return True
    return False

_TOKEN_RE = re.compile('[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\\d+')

_DIRTY_DIAPER_HINTS = (
    'dirtydiaper', 'dirty_diaper', 'soileddiaper', 'soiled_diaper',
    'stinkydiaper', 'stinky_diaper', 'wetdiaper', 'wet_diaper',
    'diaper_dirty', 'diaper_soiled', 'diaper_full', 'diaper_poop',
    'blowout', 'pooped', 'poop_diaper', 'full_diaper', 'filthydiaper',
)

_CLEAN_EXCLUSIONS = ('clean', 'fresh', 'changed', 'happy_diaper', 'dry')

_BAD_OBJECT_INTERACTION_HINTS = (
    'upgrade', 'repair', 'scrap', 'salvage', 'sell', 'clean_object', 'cleanup',
    'clean_up', 'throw_away', 'debug', 'cheat', 'picker', 'putdown', 'put_down',
    'remove', 'takeout', 'take_out', 'letout', 'let_out', 'sabotage', 'prank',
    'pet', 'dog', 'cat', 'horse',
)

_HIGHCHAIR_BAD_HINTS = (
    'clean', 'upgrade', 'repair', 'remove', 'takeout', 'take_out',
    'letout', 'let_out', 'putdown', 'put_down', 'destroy', 'picker',
)


def _tokens(name):
    return [t.lower() for t in _TOKEN_RE.findall(name or '')]


def _is_picker(affordance):
    try:
        for cls in getattr(affordance, '__mro__', ()) or ():
            if 'picker' in (getattr(cls, '__name__', '') or '').lower():
                return True
        if 'picker' in (getattr(affordance, '__name__', '') or '').lower():
            return True
    except Exception:
        pass
    return False


def _is_highchair_obj(obj):
    if obj is None:
        return False
    try:
        def_name = (getattr(getattr(obj, 'definition', None), 'name', '') or '').lower()
        cls_name = type(obj).__name__.lower()
        if 'highchair' in def_name or 'high_chair' in def_name or 'highchair' in cls_name:
            return True
        for aff in game.object_affordances(obj, None):
            nm = game.affordance_name(aff).lower()
            if 'highchair' in nm or 'high_chair' in nm:
                return True
    except Exception:
        pass
    return False


def _norm_name(s):
    return re.sub(r'\s+', ' ', (s or '').replace('_', ' ').strip().lower())


def has_dirty_diaper(sim_info, bladder_thresh=0.20):
    """Detect whether this infant/toddler has pooped / has a dirty diaper."""
    if sim_info is None:
        return False
    # 1. Inspect active buffs (most reliable in Sims 4 for infants & toddlers)
    try:
        buffs = []
        if hasattr(sim_info, 'get_buffs'):
            buffs = list(sim_info.get_buffs() or ())
        elif hasattr(sim_info, 'Buffs') and sim_info.Buffs is not None:
            buffs = list(sim_info.Buffs)
        elif hasattr(sim_info, 'buff_component') and sim_info.buff_component is not None:
            buffs = list(sim_info.buff_component)
        for b in buffs:
            bname = (getattr(b, '__name__', '') or getattr(getattr(b, 'buff_type', None), '__name__', '') or str(b)).lower()
            if not bname:
                continue
            if any(ex in bname for ex in _CLEAN_EXCLUSIONS):
                continue
            if any(h in bname for h in _DIRTY_DIAPER_HINTS):
                return True
            if 'diaper' in bname and any(w in bname for w in ('dirty', 'soiled', 'poop', 'stink', 'wet', 'full', 'mess', 'uncomfortable', 'gross')):
                return True
    except Exception:
        pass

    # 2. Inspect bladder motive for infants (infants always use diapers when bladder drops below threshold)
    try:
        if game.is_infant(sim_info):
            bl = game.motive_percent(sim_info, 'motive_Bladder')
            if bl is not None and bl < bladder_thresh:
                return True
    except Exception:
        pass
    return False


def can_eat_baby_food(sim_info):
    """True when this infant/toddler is able to eat baby food in a highchair.
    Toddlers can always eat highchair food; infants can eat baby food unless explicitly blocked
    (in live Sims 4, highchair baby-food affordances also check the infant's Sit Up milestone via aop.test)."""
    if sim_info is None:
        return False
    if game.is_toddler(sim_info):
        return True
    if game.is_infant(sim_info):
        # Optional explicit attribute/trait check if present; Sims 4's aop.test enforces Sit Up milestone natively
        if getattr(sim_info, 'can_eat_baby_food', None) is False:
            return False
        return True
    return False


def find_usable_highchair_baby_food(helper, baby):
    """Find usable (free, not in_use) highchair baby-food / try-baby-food interactions on the lot.
    Returns [(priority, affordance, target)] with lower priority = better."""
    if not can_eat_baby_food(getattr(baby, 'sim_info', None)):
        return []
    usable_chairs = []
    for obj, _affs in lot_affordances():
        if _is_highchair_obj(obj) and not game.in_use(obj):
            usable_chairs.append(obj)
    if not usable_chairs:
        return []

    usable_chairs.sort(key=lambda o: game.distance(baby, o))
    results = []
    seen = set()

    def _rank_baby_food(name):
        low = (name or '').lower()
        if not low or any(b in low for b in _HIGHCHAIR_BAD_HINTS):
            return None
        if any(k in low for k in ('trybabyfood', 'try_baby_food', 'explorefood', 'explore_food', 'babyfood', 'baby_food')):
            return 0
        if ('highchair' in low or 'high_chair' in low) and any(k in low for k in ('givefood', 'give_food', 'feed', 'food', 'meal', 'snack')):
            return 1
        return None

    for chair in usable_chairs:
        for aff in game.object_affordances(chair, None):
            if _is_picker(aff):
                continue
            r = _rank_baby_food(game.affordance_name(aff))
            if r is not None:
                key = (getattr(chair, 'id', id(chair)), aff)
                if key not in seen:
                    seen.add(key)
                    results.append((r, aff, chair))

    # Also check baby-targeted Try Baby Food affordances when a free highchair exists
    for aff in game.object_affordances(baby, None):
        if _is_picker(aff):
            continue
        r = _rank_baby_food(game.affordance_name(aff))
        if r is not None:
            key = (getattr(baby, 'id', id(baby)), aff)
            if key not in seen:
                seen.add(key)
                results.append((r, aff, baby))

    results.sort(key=lambda x: x[0])
    return results


def find_care_affordances(kind, helper, baby):
    """Find best-effort Sims 4 interactions for caring for an infant or toddler.
    kind in ('feed', 'diaper', 'bath', 'sleep', 'social', 'fun').
    Returns [(priority, affordance, target)]."""
    results = []
    seen = set()
    is_inf = game.is_infant(getattr(baby, 'sim_info', None))

    def _rank(name, on_baby):
        low = (name or '').lower()
        if not low or any(bad in low for bad in _BAD_OBJECT_INTERACTION_HINTS):
            return None
        toks = set(_tokens(name))

        if kind == 'feed':
            # Regular feeding (exclude highchair baby-food here so the 50% roll controls highchair baby food cleanly)
            if 'highchair' in low or 'high_chair' in low or 'babyfood' in low or 'baby_food' in low or 'trybabyfood' in low or 'explorefood' in low:
                return None
            if 'bottle' in toks or 'breastfeed' in toks or 'bottlefeed' in low or 'breast_feed' in low:
                return 0 if on_baby else 2
            if 'feed' in toks or 'feeding' in toks:
                if on_baby or ('infant' in toks or 'toddler' in toks or 'baby' in toks):
                    return 1 if on_baby else 3
            if 'give' in toks and ('food' in toks or 'meal' in toks or 'drink' in toks or 'snack' in toks):
                if on_baby or 'toddler' in toks or 'infant' in toks:
                    return 2 if on_baby else 4
            return None

        if kind == 'diaper':
            if 'diaper' in toks and ('change' in toks or 'changing' in toks or 'fresh' in toks or on_baby):
                return 0 if on_baby else 1
            if 'diaper' in low and ('change' in low or 'infant' in low or 'toddler' in low):
                return 1 if on_baby else 2
            if not is_inf and 'potty' in toks and ('train' in toks or 'help' in toks or 'use' in toks):
                return 3
            return None

        if kind == 'bath':
            if 'diaper' in toks:
                return None
            if ('bath' in toks or 'bathe' in toks or 'bathtub' in toks) and (
                on_baby or 'infant' in toks or 'toddler' in toks or 'baby' in toks or 'give' in toks or 'sponge' in toks
            ):
                return 0 if on_baby else 1
            if ('wash' in toks or 'clean' in toks) and ('infant' in toks or 'toddler' in toks or 'baby' in toks):
                return 2
            return None

        if kind == 'sleep':
            if ('put' in toks or 'tuck' in toks or 'soothe' in toks or 'rock' in toks or 'sleep' in toks) and (
                'bed' in toks or 'crib' in toks or 'sleep' in toks or 'nap' in toks or 'tuck' in toks
            ):
                if on_baby or 'crib' in toks or 'toddler' in toks or 'infant' in toks:
                    return 0 if on_baby else 1
            return None

        if kind == 'social':
            if on_baby and any(k in toks for k in ('cuddle', 'hug', 'hold', 'snuggle', 'comfort', 'soothe', 'talk', 'babble', 'coo', 'bounce', 'kiss', 'love', 'chat', 'affection')):
                return 0
            return None

        if kind == 'fun':
            if on_baby and any(k in toks for k in ('play', 'peekaboo', 'tickle', 'read', 'story', 'silly', 'dance', 'airplane', 'roughhouse', 'flashcard', 'entertain', 'funny')):
                return 0
            if not on_baby and any(k in toks for k in ('dollhouse', 'toy', 'blocks', 'playmat')) and ('play' in toks or 'toddler' in toks or 'infant' in toks):
                return 2
            return None

        return None

    for aff in game.object_affordances(baby, None):
        if _is_picker(aff):
            continue
        r = _rank(game.affordance_name(aff), on_baby=True)
        if r is not None:
            key = (getattr(baby, 'id', id(baby)), aff)
            if key not in seen:
                seen.add(key)
                results.append((r, aff, baby))

    # Lot objects (e.g. bathtub for bath, changing table for diaper, crib/toddler bed for sleep, playmat for fun)
    if kind in ('bath', 'diaper', 'sleep', 'fun', 'feed'):
        for obj, affs in lot_affordances():
            if kind in ('bath', 'diaper', 'sleep') and game.in_use(obj):
                continue
            for aff in affs:
                if _is_picker(aff):
                    continue
                r = _rank(game.affordance_name(aff), on_baby=False)
                if r is not None:
                    key = (getattr(obj, 'id', id(obj)), aff)
                    if key not in seen:
                        seen.add(key)
                        results.append((r + 5, aff, obj))

    results.sort(key=lambda x: (x[0], game.distance(baby, x[2])))
    return results


class BabyCareState:

    def __init__(self, baby_id):
        self.baby_id = baby_id
        self.kind = None          # 'feed', 'diaper', 'bath', 'sleep', 'social', 'fun'
        self.helper_id = None
        self.pushed_affs = set()
        self.active = False       # True once care interaction was pushed and running/queued
        self.was_diaper = False   # Track diaper change so we check Hygiene < 50% right after!
        self.needs_bath_followup = False
        self.attempts = 0
        self.cooldown_until = 0
        self.last_mode = ''       # e.g. 'baby_food', 'bottle', 'diaper', 'bath'
        self.misses = {}          # need -> times its care ended (or was refused) with the need still unmet
        self.skip_until = {}      # need -> tick until which this need is set aside so the next need gets care
        self.skip_len = {}        # need -> how long it was set aside last time (doubles while it keeps failing)
        self.waiting_note = ''    # why nobody is sent right now (logged once when it changes)


class BabyCareRunner:

    def __init__(self):
        self.alarm = None
        self.states = {}  # baby_id -> BabyCareState
        self._tick_no = 0

    def start(self):
        self.stop()
        cfg = config.get()
        if not cfg.get('enabled', True) or not registry.is_module_enabled(MODULE_ID):
            return
        minutes = max(1, int(cfg.get('check_every_sim_minutes', 2)))
        self.alarm = alarms.add_alarm(self, date_and_time.create_time_span(minutes=minutes), self._on_alarm, repeating=True)
        log.info('[baby_care] started; checking every {} Sim minute(s)'.format(minutes))

    def stop(self):
        if self.alarm is not None:
            try:
                alarms.cancel_alarm(self.alarm)
            except Exception:
                pass
            self.alarm = None
        self.states.clear()
        registry.release_sim(MODULE_ID)

    def _on_alarm(self, _handle):
        try:
            self.tick()
        except Exception:
            log.error('[baby_care] tick failed')

    def _sim_by_id(self, sim_id):
        for sim in game.instanced_sims():
            if sim.sim_id == sim_id:
                return sim
        return None

    def _helper_still_caring(self, helper, baby, st):
        if helper is None:
            return False
        try:
            for si, _r in list(game.sim_interactions(helper)):
                aff = getattr(si, 'affordance', None)
                if aff in st.pushed_affs:
                    return True
                if getattr(si, 'target', None) is baby:
                    return True
        except Exception:
            pass
        return False

    def _custom_caregiver_ranks(self, baby, cfg):
        """Return (id_ranks, name_ranks) dicts mapping caregiver sim_id / normalized name -> 0-based priority rank
        for this specific infant/toddler from config['baby_caregivers']."""
        id_ranks = {}
        name_ranks = {}
        all_map = cfg.get('baby_caregivers') if isinstance(cfg, dict) else None
        if not isinstance(all_map, dict) or not all_map:
            return id_ranks, name_ranks

        entry = all_map.get(str(baby.sim_id))
        if not isinstance(entry, dict):
            b_norm = _norm_name(game.sim_name(baby.sim_info))
            if b_norm:
                for k, v in all_map.items():
                    if isinstance(v, dict) and _norm_name(v.get('baby_name', '')) == b_norm:
                        entry = v
                        break
                    if _norm_name(k) == b_norm and isinstance(v, dict):
                        entry = v
                        break
        if not isinstance(entry, dict):
            return id_ranks, name_ranks

        cgs = entry.get('caregivers') or []
        if not isinstance(cgs, list):
            return id_ranks, name_ranks
        for idx, item in enumerate(cgs):
            if isinstance(item, dict):
                cid = item.get('id')
                if cid is not None:
                    try:
                        id_ranks.setdefault(int(cid), idx)
                    except Exception:
                        pass
                cname = _norm_name(item.get('name', ''))
                if cname:
                    name_ranks.setdefault(cname, idx)
            elif isinstance(item, str):
                cname = _norm_name(item)
                if cname:
                    name_ranks.setdefault(cname, idx)
        return id_ranks, name_ranks

    def _pick_caregiver(self, baby, exclude_ids=None, cfg=None):
        info = getattr(baby, 'sim_info', None)
        if info is None:
            return None
        hh = getattr(info, 'household_id', None)
        exclude_ids = exclude_ids or set()
        cfg = cfg if cfg is not None else config.get()
        id_ranks, name_ranks = self._custom_caregiver_ranks(baby, cfg)
        best = None
        best_score = None
        for s in game.instanced_sims():
            if s.sim_id == baby.sim_id:
                continue
            si = getattr(s, 'sim_info', None)
            if si is None or getattr(si, 'household_id', None) != hh:
                continue
            if not game.is_teen_or_older(si):
                continue
            already_claiming_other = s.sim_id in exclude_ids
            player_busy = False
            asleep = False
            busy = False
            try:
                for inter, _r in game.sim_interactions(s):
                    if game.is_idle_or_posture(inter):
                        continue
                    busy = True
                    if game.is_user_directed(inter):
                        player_busy = True
                    nm = game.affordance_name(getattr(inter, 'affordance', None)).lower()
                    if 'sleep' in nm or 'nap' in nm:
                        asleep = True
            except Exception:
                pass
            custom_idx = id_ranks.get(s.sim_id)
            if custom_idx is None:
                custom_idx = name_ranks.get(_norm_name(game.sim_name(si)))
            custom_tier = 0 if custom_idx is not None else 1
            cg_prio = game.caregiver_priority(s, baby)
            score = (
                1 if already_claiming_other else 0,
                1 if player_busy else 0,
                custom_tier,
                custom_idx if custom_idx is not None else 999,
                cg_prio,
                1 if asleep else 0,
                1 if busy and not asleep else 0,
                game.distance(baby, s),
            )
            if best_score is None or score < best_score:
                best, best_score = s, score
        return best

    def _determine_need(self, baby, st, cfg):
        """The most urgent unmet need (see _determine_needs), or None."""
        needs = self._determine_needs(baby, st, cfg)
        return needs[0] if needs else None

    def _determine_needs(self, baby, st, cfg):
        """Every unmet need of the baby/toddler, most urgent first (per-need thresholds, default 20%).
        Priority: Hunger -> Pooped/Dirty Diaper -> Hygiene -> Energy -> Bladder -> Social -> Fun."""
        out = []
        for kind in self._unmet_needs(baby, st, cfg):
            if kind not in out:
                out.append(kind)
        return out

    def _unmet_needs(self, baby, st, cfg):
        info = baby.sim_info
        bath_thresh = float(cfg.get('bath_after_diaper_threshold', 50)) / 100.0

        # Mandatory bath follow-up after changing a dirty diaper when hygiene is still < 50%!
        if st.needs_bath_followup:
            hyg = game.motive_percent(info, 'motive_Hygiene')
            if hyg is None or hyg < bath_thresh:
                yield 'bath'
            else:
                st.needs_bath_followup = False

        t_hunger = config.threshold_for(cfg, 'hunger')
        t_hygiene = config.threshold_for(cfg, 'hygiene')
        t_bladder = config.threshold_for(cfg, 'bladder')
        t_energy = config.threshold_for(cfg, 'energy')
        t_social = config.threshold_for(cfg, 'social')
        t_fun = config.threshold_for(cfg, 'fun')

        hunger = game.motive_percent(info, 'motive_Hunger')
        hygiene = game.motive_percent(info, 'motive_Hygiene')
        bladder = game.motive_percent(info, 'motive_Bladder')
        energy = game.motive_percent(info, 'motive_Energy')
        social = game.motive_percent(info, 'motive_Social')
        fun = game.motive_percent(info, 'motive_Fun')
        dirty = has_dirty_diaper(info, bladder_thresh=t_bladder)

        # Priority order: Hunger -> Pooped/Dirty Diaper -> Hygiene -> Energy -> Bladder -> Social -> Fun
        if hunger is not None and hunger < t_hunger:
            yield 'feed'
        if dirty:
            yield 'diaper'
        if hygiene is not None and hygiene < t_hygiene:
            yield 'bath'
        if energy is not None and energy < t_energy:
            yield 'sleep'
        if bladder is not None and bladder < t_bladder:
            yield 'diaper'
        if social is not None and social < t_social:
            yield 'social'
        if fun is not None and fun < t_fun:
            yield 'fun'

    def _miss(self, baby, st, need, why):
        n = st.misses.get(need, 0) + 1
        st.misses[need] = n
        if n >= MISSES_BEFORE_SKIP:
            st.misses[need] = 0
            first = need not in st.skip_len
            length = min(MAX_SKIP_TICKS, st.skip_len.get(need, SKIP_TICKS // 2) * 2)
            st.skip_len[need] = length
            st.skip_until[need] = self._tick_no + length
            if first:   # once per streak, not on every retry
                log.info('[baby_care] {}: {} for {}; set aside for now, other needs first'.format(
                    game.sim_name(baby.sim_info), why, need))

    def _note(self, baby, st, note):
        if note != st.waiting_note:
            st.waiting_note = note
            if note:
                log.info('[baby_care] {}: {}'.format(game.sim_name(baby.sim_info), note))

    def _someone_else_caring(self, baby, st):
        """A Sim the player sent to this baby/toddler (an ordered interaction with them that this module did not
        push): leave the baby to them instead of sending another caregiver, who would get in their way."""
        for s in game.instanced_sims():
            if s is baby or getattr(s, 'sim_id', None) == baby.sim_id:
                continue
            for si, _running in game.sim_interactions(s):
                if getattr(si, 'target', None) is not baby or not game.is_user_directed(si):
                    continue
                if s.sim_id == st.helper_id and getattr(si, 'affordance', None) in st.pushed_affs:
                    continue
                return s
        return None

    def _push_care(self, helper, baby, kind, st, cfg):
        """Push the appropriate care interaction (including 50% highchair baby food roll for feed)."""
        if kind == 'feed':
            chance = float(cfg.get('baby_food_chance', 50)) / 100.0
            hc_cands = find_usable_highchair_baby_food(helper, baby)
            if hc_cands and chance > 0.0 and random.random() < chance:
                for _prio, aff, target in hc_cands[:3]:
                    if game.push(helper, aff, target):
                        st.pushed_affs.add(aff)
                        st.last_mode = 'baby_food'
                        log.info('[baby_care] {} guiding {} to try baby food ({})'.format(
                            game.sim_name(helper.sim_info), game.sim_name(baby.sim_info), game.affordance_name(aff)))
                        return True
            # Regular feeding (bottle / breastfeed / toddler food), or fallback if highchair refused
            reg_cands = find_care_affordances('feed', helper, baby)
            for _prio, aff, target in reg_cands[:4]:
                if game.push(helper, aff, target):
                    st.pushed_affs.add(aff)
                    st.last_mode = 'regular_feed'
                    log.info('[baby_care] {} feeding {} ({})'.format(
                        game.sim_name(helper.sim_info), game.sim_name(baby.sim_info), game.affordance_name(aff)))
                    return True
            # Last resort: if regular feed failed but highchair exists, try highchair
            for _prio, aff, target in hc_cands[:2]:
                if game.push(helper, aff, target):
                    st.pushed_affs.add(aff)
                    st.last_mode = 'baby_food'
                    return True
            return False

        cands = find_care_affordances(kind, helper, baby)
        for _prio, aff, target in cands[:4]:
            if game.push(helper, aff, target):
                st.pushed_affs.add(aff)
                st.last_mode = kind
                log.info('[baby_care] {} doing {} for {} ({})'.format(
                    game.sim_name(helper.sim_info), kind, game.sim_name(baby.sim_info), game.affordance_name(aff)))
                return True
        return False

    def _cancel_lower_priority_actions(self, helper, keep_affs):
        """Preempt non-player interactions (e.g. scheduled sleep/eat/shower) since baby_care > schedules."""
        try:
            for si, _r in list(game.sim_interactions(helper)):
                if game.is_idle_or_posture(si):
                    continue
                if game.is_user_directed(si):
                    continue
                if not game.is_autonomous(si) and getattr(si, 'crafting_process', None) is not None:
                    continue
                if getattr(si, 'affordance', None) in keep_affs:
                    continue
                game.cancel(si, 'SimKit BetterBabyCare: higher priority baby/toddler care')
        except Exception:
            pass

    def tick(self):
        if config.has_disk_changed():
            config.load()
        cfg = config.get()
        if not cfg.get('enabled', True) or not registry.is_module_enabled(MODULE_ID):
            registry.release_sim(MODULE_ID)
            return

        self._tick_no += 1
        bath_thresh = float(cfg.get('bath_after_diaper_threshold', 50)) / 100.0

        babies = []
        for s in game.instanced_sims():
            info = getattr(s, 'sim_info', None)
            if info is None:
                continue
            if not game.in_active_household(info):
                continue
            if game.is_infant(info) or game.is_toddler(info):
                babies.append(s)

        active_baby_ids = {b.sim_id for b in babies}
        for bid in list(self.states):
            if bid not in active_baby_ids:
                old = self.states.pop(bid)
                if old.helper_id is not None:
                    registry.release_sim(MODULE_ID, old.helper_id)

        claimed_helpers = set()
        for baby in babies:
            st = self.states.get(baby.sim_id)
            if st is None:
                st = BabyCareState(baby.sim_id)
                self.states[baby.sim_id] = st

            if st.active and st.helper_id is not None:
                helper = self._sim_by_id(st.helper_id)
                if self._helper_still_caring(helper, baby, st):
                    registry.claim_sim(
                        MODULE_ID, helper.sim_id, priority=CLAIM_PRIORITY,
                        reason='caring for baby/toddler', target_id=baby.sim_id,
                    )
                    claimed_helpers.add(helper.sim_id)
                    continue
                # Care interaction just finished!
                registry.release_sim(MODULE_ID, st.helper_id)
                st.active = False
                st.helper_id = None
                st.pushed_affs.clear()
                if st.was_diaper:
                    st.was_diaper = False
                    hyg = game.motive_percent(baby.sim_info, 'motive_Hygiene')
                    if hyg is not None and hyg < bath_thresh:
                        st.needs_bath_followup = True
                        st.attempts = 0
                        log.info('[baby_care] {} hygiene {:.0f}% (< {:.0f}%) after diaper change -> switching to bath'.format(
                            game.sim_name(baby.sim_info), hyg * 100.0, bath_thresh * 100.0))
                    else:
                        st.needs_bath_followup = False
                elif st.kind == 'bath':
                    st.needs_bath_followup = False
                if st.kind and st.kind in self._determine_needs(baby, st, cfg):
                    self._miss(baby, st, st.kind, 'care ended but the need is still unmet')
                elif st.kind:
                    st.misses.pop(st.kind, None)
                st.kind = None

            if self._tick_no < st.cooldown_until:
                continue

            # Asleep in their crib / bed: nothing to do (energy stays low while they sleep).
            if in_bed(baby):
                self._note(baby, st, 'asleep in bed; no care needed')
                continue
            other = self._someone_else_caring(baby, st)
            if other is not None:
                self._note(baby, st, '{} is taking care of them (your order); not sending anyone'.format(
                    game.sim_name(other.sim_info)))
                continue

            all_needs = self._determine_needs(baby, st, cfg)
            for k in list(st.skip_len):
                if k not in all_needs:   # that need is met now: next time it fails, start over
                    st.skip_len.pop(k, None)
                    st.skip_until.pop(k, None)
                    st.misses.pop(k, None)
            if not all_needs:
                st.attempts = 0
                self._note(baby, st, '')
                continue
            # A need whose care keeps failing (e.g. a passed-out toddler cannot be fed) is set aside for a while so
            # the next need (e.g. putting them to bed) is cared for instead of retrying the same thing forever.
            # When every need is set aside, nothing is tried until one is due again.
            needs = [k for k in all_needs if self._tick_no >= st.skip_until.get(k, 0)]
            if not needs:
                continue
            self._note(baby, st, '')

            helper = self._pick_caregiver(baby, exclude_ids=claimed_helpers, cfg=cfg)
            if helper is None:
                game.warn_once('bc_nohelper_{}'.format(baby.sim_id), '[baby_care] {} needs {} but no caregiver is available'.format(
                    game.sim_name(baby.sim_info), ', '.join(all_needs)))
                continue

            # Claim caregiver BEFORE pushing so Schedules autonomy_block never blocks the pushed interaction!
            registry.claim_sim(
                MODULE_ID, helper.sim_id, priority=CLAIM_PRIORITY,
                reason='caring for baby/toddler', target_id=baby.sim_id,
            )
            pushed_need = None
            for need in needs:
                if self._push_care(helper, baby, need, st, cfg):
                    pushed_need = need
                    break
                self._miss(baby, st, need, 'no care interaction could be started')
            if pushed_need is not None:
                need = pushed_need
                self._cancel_lower_priority_actions(helper, st.pushed_affs)
                st.kind = need
                st.helper_id = helper.sim_id
                st.active = True
                st.was_diaper = (need == 'diaper')
                st.attempts = 0
                claimed_helpers.add(helper.sim_id)
            else:
                need = needs[0]
                registry.release_sim(MODULE_ID, helper.sim_id)
                st.attempts += 1
                if st.attempts >= MAX_ATTEMPTS:
                    st.attempts = 0
                    st.cooldown_until = self._tick_no + COOLDOWN_TICKS
                    if need == 'bath':
                        st.needs_bath_followup = False

    def live_sim_state(self, sim_info, sim=None):
        """Expose live status in SimKit_live.json for the panel's Live Monitor."""
        sid = getattr(sim_info, 'sim_id', None)
        if sid is None:
            return {}
        for st in self.states.values():
            if st.active and st.helper_id == sid:
                return {'baby_care_role': 'caregiver', 'baby_care_kind': st.kind or ''}
            if st.active and st.baby_id == sid:
                return {'baby_care_role': 'recipient', 'baby_care_kind': st.kind or ''}
        return {}


RUNNER = BabyCareRunner()
