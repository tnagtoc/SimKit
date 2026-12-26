"""Relationship, buff and interaction helpers for Devoted Partner (thin wrappers around the game's own API)."""
import services

from simkit_core import game, log

_buff_cache = {}
_bit_cache = {}


def sim_info(sim_id):
    try:
        return services.sim_info_manager().get(sim_id)
    except Exception:
        return None


def _tracks():
    from relationships.relationship_track import RelationshipTrack
    return RelationshipTrack.FRIENDSHIP_TRACK, RelationshipTrack.ROMANCE_TRACK


def scores(info, other_id):
    """(friendship, romance) between two Sims. The game keeps ONE shared value per pair."""
    try:
        fri, rom = _tracks()
        tr = info.relationship_tracker
        f = tr.get_relationship_score(other_id, fri)
        r = tr.get_relationship_score(other_id, rom)
        return float(f or 0.0), float(r or 0.0)
    except Exception:
        game.warn_once('dv_scores', '[devoted] could not read relationship scores')
        return 0.0, 0.0


def reset_scores(info, other_id):
    """Friendship and romance between the two back to zero."""
    try:
        fri, rom = _tracks()
        tr = info.relationship_tracker
        tr.set_relationship_score(other_id, 0, fri)
        tr.set_relationship_score(other_id, 0, rom)
    except Exception:
        game.warn_once('dv_reset', '[devoted] could not reset relationship scores')


def set_romance(info, other_id, value):
    try:
        info.relationship_tracker.set_relationship_score(other_id, value, _tracks()[1])
    except Exception:
        game.warn_once('dv_set_rom', '[devoted] could not set romance')


def _romantic_bits():
    from relationships.global_relationship_tuning import RelationshipGlobalTuning as G
    bits = []
    for b in (getattr(G, 'MARRIAGE_RELATIONSHIP_BIT', None), getattr(G, 'ENGAGEMENT_RELATIONSHIP_BIT', None)):
        if b is not None:
            bits.append(b)
    for b in getattr(G, 'SIGNIFICANT_OTHER_RELATIONSHIP_BITS', None) or ():
        if b is not None and b not in bits:
            bits.append(b)
    return bits


def spouse_id(info):
    for holder in (getattr(info, 'relationship_tracker', None), info):
        try:
            v = getattr(holder, 'spouse_sim_id', None)
            if v:
                return v
        except Exception:
            pass
    return None


def romantic_partner_ids(info):
    """Ids of everyone this Sim is married to, engaged to or going steady with."""
    out = set()
    sp = spouse_id(info)
    if sp:
        out.add(sp)
    try:
        bits = _romantic_bits()
        tr = info.relationship_tracker
        for other_id in list(tr.target_sim_gen()):
            for b in bits:
                if tr.has_bit(other_id, b):
                    out.add(other_id)
                    break
    except Exception:
        game.warn_once('dv_partners', '[devoted] could not read romantic partners')
    return out


def clear_romance_with_others(info, keep_id):
    """Romance between this Sim and anyone but keep_id back to zero (friendship untouched), so nobody else stays a
    romantic interest. Returns the ids that were cleared."""
    cleared = []
    try:
        _fri, rom = _tracks()
        tr = info.relationship_tracker
        for other_id in list(tr.target_sim_gen()):
            if other_id == keep_id:
                continue
            v = tr.get_relationship_score(other_id, rom)
            if v is not None and float(v) > 0:
                tr.set_relationship_score(other_id, 0, rom)
                cleared.append(other_id)
    except Exception:
        game.warn_once('dv_clear_rom', '[devoted] could not clear romance with others')
    return cleared


def _find_bit(words):
    key = ('bit',) + tuple(words)
    if key in _bit_cache:
        return _bit_cache[key]
    found = None
    try:
        import sims4.resources
        mgr = services.get_instance_manager(sims4.resources.Types.RELATIONSHIP_BIT)
        cands = []
        for t in mgr.types.values():
            n = (getattr(t, '__name__', '') or '').lower()
            if all(w in n for w in words):
                cands.append((len(n), n, t))
        if cands:
            cands.sort(key=lambda c: (c[0], c[1]))
            found = cands[0][2]
            log.info('[devoted] using relationship bit {}'.format(cands[0][1]))
    except Exception:
        pass
    _bit_cache[key] = found
    return found


def end_romance(info_a, info_b, reset):
    """End marriage / engagement / dating between the two Sims; optionally reset their scores to zero."""
    was_married = spouse_id(info_a) == info_b.sim_id or spouse_id(info_b) == info_a.sim_id
    try:
        bits = _romantic_bits()
    except Exception:
        bits = []
    for a, b in ((info_a, info_b), (info_b, info_a)):
        tr = getattr(a, 'relationship_tracker', None)
        if tr is None:
            continue
        for bit in bits:
            try:
                if tr.has_bit(b.sim_id, bit):
                    tr.remove_relationship_bit(b.sim_id, bit)
            except Exception:
                pass
        if spouse_id(a) == b.sim_id:
            for holder in (tr, a):
                try:
                    holder.update_spouse_sim_id(None)
                    break
                except Exception:
                    continue
        # The game's "divorced" / "broken up" marker, when it can be found.
        ex_bit = _find_bit(('divorced',)) if was_married else (_find_bit(('broken', 'up')) or _find_bit(('brokenup',)))
        if ex_bit is not None:
            try:
                tr.add_relationship_bit(b.sim_id, ex_bit)
            except Exception:
                pass
    if reset:
        reset_scores(info_a, info_b.sim_id)
    log.info('[devoted] ended the {} between {} and {}{}'.format(
        'marriage' if was_married else 'relationship', game.sim_name(info_a), game.sim_name(info_b),
        ' (relationship reset to zero)' if reset else ''))
    return was_married


def can_marry(info_a, info_b):
    """Both adults and not family. Nothing else is asked."""
    try:
        from sims.sim_info_types import Age
        grown = (Age.YOUNGADULT, Age.ADULT, Age.ELDER)
        return info_a.age in grown and info_b.age in grown and bool(info_a.incest_prevention_test(info_b))
    except Exception:
        game.warn_once('dv_can_marry', '[devoted] could not check whether two Sims can marry')
        return False


def engaged(info_a, info_b):
    try:
        from relationships.global_relationship_tuning import RelationshipGlobalTuning as G
        return bool(info_a.relationship_tracker.has_bit(info_b.sim_id, G.ENGAGEMENT_RELATIONSHIP_BIT))
    except Exception:
        return False


def leave_others(info_a, info_b):
    """A Sim has one spouse: before these two get engaged, a marriage or engagement of either to someone else ends
    (relationship values stay). Returns [(sim info, partner info, was married)]."""
    ended = []
    for a, b in ((info_a, info_b), (info_b, info_a)):
        for pid in romantic_partner_ids(a) - {b.sim_id}:
            other = sim_info(pid)
            if other is not None and (pid == spouse_id(a) or engaged(a, other)):
                ended.append((a, other, end_romance(a, other, reset=False)))
    return ended


def find_buff(word_sets):
    """First game buff whose tuning name holds every word of one of the word sets (shortest name wins)."""
    key = tuple(tuple(w) for w in word_sets)
    if key in _buff_cache:
        return _buff_cache[key]
    found = None
    try:
        import sims4.resources
        mgr = services.get_instance_manager(sims4.resources.Types.BUFF)
        names = [((getattr(t, '__name__', '') or '').lower(), t) for t in mgr.types.values()]
        for words in word_sets:
            cands = [(len(n), n, t) for n, t in names
                     if all(w in n for w in words) and not any(x in n for x in ('hidden', 'cooldown', 'internal', 'tracker'))]
            if cands:
                cands.sort(key=lambda c: (c[0], c[1]))
                found = cands[0][2]
                log.info('[devoted] using moodlet {}'.format(cands[0][1]))
                break
    except Exception:
        pass
    _buff_cache[key] = found
    return found


# The full name of a real moodlet first: the shortest name alone can be a hidden trait buff.
GUILT_BUFF = (('buff_sentiment_guilty_sad_primary_generic',), ('guilt',), ('remorse',))
SAD_BUFF = (('divorce', 'sad'), ('breakup', 'sad'), ('heartbroken',), ('heartbreak',))
JEALOUS_BUFF = (('buff_jealousy_loveinterest',), ('jealousy',))
CALM_BUFF = (('buff_compassionate_emotionscalmed',),)


def is_jealous(info):
    """True while the Sim has one of the game's jealousy moodlets."""
    try:
        return any('jealousy' in game.affordance_name(getattr(b, 'buff_type', None)).lower() for b in info.Buffs)
    except Exception:
        return False


def add_buff(info, word_sets):
    bt = find_buff(word_sets)
    if bt is None:
        return False
    for call in (lambda: info.add_buff_from_op(bt, buff_reason=None),
                 lambda: info.add_buff(bt)):
        try:
            call()
            return True
        except Exception:
            continue
    return False


def pregnancy_partner_id(info):
    """Id of the other parent if this Sim is pregnant, else None."""
    try:
        pt = getattr(info, 'pregnancy_tracker', None)
        if pt is None or not pt.is_pregnant:
            return None
        partner = pt.get_partner()
        return getattr(partner, 'sim_id', None)
    except Exception:
        return None


def in_active_household(info):
    try:
        return game.in_active_household(info)
    except Exception:
        return False


def ask_yes_no(owner_info, title, text, ok_text, cancel_text, on_answer):
    """Game dialog with two buttons; on_answer(True/False). Returns False if it could not be shown."""
    try:
        from sims4.localization import LocalizationHelperTuning as L
        from ui.ui_dialog import UiDialogOkCancel, ButtonType
        dlg = UiDialogOkCancel.TunableFactory().default(
            owner_info,
            text=lambda *a, **k: L.get_raw_text(text),
            title=lambda *a, **k: L.get_raw_text(title),
            text_ok=lambda *a, **k: L.get_raw_text(ok_text),
            text_cancel=lambda *a, **k: L.get_raw_text(cancel_text),
        )

        def _cb(d):
            try:
                on_answer(d.response == ButtonType.DIALOG_RESPONSE_OK)
            except Exception:
                log.error('[devoted] answer handling failed')

        dlg.add_listener(_cb)
        dlg.show_dialog()
        return True
    except Exception:
        game.warn_once('dv_dialog', '[devoted] could not show the dialog')
        return False


def notify_from(info, text):
    """Notification with this Sim's picture."""
    try:
        from distributor.shared_messages import IconInfoData
        from sims4.localization import LocalizationHelperTuning as L
        from ui.ui_dialog_notification import UiDialogNotification
        sim = info.get_sim_instance()
        dlg = UiDialogNotification.TunableFactory().default(
            info, text=lambda *a, **k: L.get_raw_text(text), title=lambda *a, **k: L.get_raw_text(game.sim_name(info)))
        dlg.show_dialog(icon_override=IconInfoData(obj_instance=sim or info))
        return True
    except Exception:
        game.warn_once('dv_notify', '[devoted] could not show the notification')
        return False


# ---- interaction names -------------------------------------------------------------------------

ROMANCE_WORDS = (
    'romance', 'romantic', 'flirt', 'kiss', 'woohoo', 'makeout', 'make_out', 'propose', 'proposal',
    'marry', 'marriage', 'wedding', 'elope', 'engage', 'trytobaby', 'try_for_baby', 'tryforbaby',
    'seduc', 'smooch', 'gosteady', 'go_steady', 'askondate', 'ask_on_date', 'ask_to_be', 'pickupline',
    'pick_up_line', 'lovey', 'serenade', 'cuddle', 'snuggle', 'attraction',
)
WW_SEX_WORDS = ('sex', 'woohoo', 'seduc', 'strip', 'naked', 'masturbat', 'join', 'threesome', 'orgy')


def is_ww_interaction_name(name):
    n = (name or '').lower()
    return 'wickedwhims' in n or 'turbodriver' in n or n.startswith('ww') or '_ww_' in n


def is_ww_sex_name(name):
    n = (name or '').lower()
    return is_ww_interaction_name(n) and any(w in n for w in WW_SEX_WORDS)


def is_romantic_name(name):
    n = (name or '').lower()
    return any(w in n for w in ROMANCE_WORDS) or is_ww_sex_name(n)


def is_intimate_name(name):
    """WooHoo / Try for Baby / WW sex: the acts that make a devoted Sim jealous."""
    n = (name or '').lower()
    return 'woohoo' in n or 'trytobaby' in n or 'try_for_baby' in n or 'tryforbaby' in n or is_ww_sex_name(n)


def _intimate_with(sim, seen):
    """Sims that are being intimate with this Sim right now."""
    out = []
    for si, running in game.sim_interactions(sim):
        if running and is_intimate_name(game.affordance_name(getattr(si, 'affordance', None))):
            out.extend(o for o in si_other_sims(si, sim, False) if o not in seen)
    return out


def _intimate_on(obj):
    """Sims being intimate on this object (a bed, a hot tub, ...) right now."""
    whole = getattr(obj, 'part_owner', None) or obj
    out = []
    for sim in game.instanced_sims():
        for si, running in game.sim_interactions(sim):
            tgt = getattr(si, 'target', None)
            if running and tgt is not None and (getattr(tgt, 'part_owner', None) or tgt) is whole \
                    and is_intimate_name(game.affordance_name(getattr(si, 'affordance', None))):
                out.append(sim)
                break
    return out


def si_other_sims(si, actor, joining=True):
    """Other Sims taking part in an interaction: its target, its target-Sim and picked participants, whoever it joins,
    and (joining) those already being intimate with them or on the same object."""
    out = []

    def add(sims):
        for s in sims:
            if getattr(s, 'sim_info', None) is not None and s is not actor and s not in out:
                out.append(s)
    tgt = getattr(si, 'target', None)
    add([tgt])
    add([getattr(getattr(si, 'join_interaction', None), 'sim', None)])
    try:
        from interactions import ParticipantType
        for kind in ('TargetSim', 'PickedSim'):
            kind = getattr(ParticipantType, kind, None)
            if kind is not None:
                found = [p for p in si.get_participants(kind) or ()]
                add([p if getattr(p, 'sim_info', None) is not None or not hasattr(p, 'get_sim_instance')
                     else p.get_sim_instance() for p in found])
    except Exception:
        pass
    if joining and is_intimate_name(game.affordance_name(getattr(si, 'affordance', None))):
        try:
            for sim in list(out):
                add(_intimate_with(sim, out))
            if tgt is not None and getattr(tgt, 'sim_info', None) is None:
                add(_intimate_on(tgt))
        except Exception:
            game.warn_once('dv_joining', '[devoted] could not see who is already there')
    return out
