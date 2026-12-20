"""A devoted Sim feels no attraction to anyone but their object of devotion.

The game's attraction (Lovestruck) is a one-way value from one Sim towards another, worked out from the first
Sim's turn-ons and turn-offs. For a devoted Sim we keep that value towards everyone else at most neutral (the
game's own starting value): no attraction, while turn-offs can still make it lower. Their attraction towards the
object of devotion, and everyone else's attraction, stay exactly as the game works them out.
"""
import services

from simkit_core import game, log
from simkit_devoted import block

_logged = set()


def _track_and_base():
    try:
        from relationships.attraction_tuning import AttractionTuning
    except Exception:
        return None, 0.0
    track = getattr(AttractionTuning, 'ATTRACTION_RELATIONSHIP_TRACK', None)
    return track, float(getattr(AttractionTuning, 'BASE_ATTRACTION_VALUE', 0) or 0)


def cap(actor_id, target_id):
    """Attraction from actor towards target down to neutral if it is above it. True if it was lowered."""
    track, base = _track_and_base()
    if track is None:
        return False
    try:
        rs = services.relationship_service()
        if rs is None or not rs.has_relationship_track(actor_id, target_id, track):
            return False
        v = rs.get_relationship_score(actor_id, target_id, track)
        if v is None or float(v) <= base:
            return False
        rs.set_relationship_score(actor_id, target_id, base, track)
        key = (actor_id, target_id)
        if key not in _logged and len(_logged) < 2000:
            _logged.add(key)
            log.info('[devoted] attraction of {} towards {} kept neutral (was {:.0f})'.format(actor_id, target_id, float(v)))
        return True
    except Exception:
        game.warn_once('dv_attr', '[devoted] could not adjust attraction')
        return False


def sweep(devoted_id, object_id):
    """Every attraction the devoted Sim already has towards someone other than the object of devotion."""
    track, _base = _track_and_base()
    if track is None:
        return
    try:
        rs = services.relationship_service()
        rels = rs.get_all_sim_relationships(devoted_id) if rs is not None else []
    except Exception:
        return
    for rel in rels:
        try:
            other = rel.get_other_sim_id(devoted_id)
        except Exception:
            continue
        if other is not None and other != object_id:
            cap(devoted_id, other)


def keep_pair(devoted_id, object_id):
    """The attraction between the devoted Sim and the object of devotion (both directions) must stay as the game
    works it out. When the game removes a Sim's attraction tracks after a relationship-bit change (the breakups and
    romance resets this module makes cause such changes), it only adds them back when knowledge changes; so if a
    track of this pair is missing we ask the game to recalculate it (AttractionService.refresh_attraction), which
    uses the game's own rules and value. Returns the directions that were restored."""
    track, _base = _track_and_base()
    if track is None:
        return []
    try:
        rs = services.relationship_service()
        svc = services.get_attraction_service()
    except Exception:
        return []
    if rs is None or svc is None:
        return []
    restored = []
    for a, b in ((devoted_id, object_id), (object_id, devoted_id)):
        try:
            if rs.has_relationship_track(a, b, track):
                continue
            svc.refresh_attraction(a, b)
            if rs.has_relationship_track(a, b, track):
                restored.append((a, b))
                log.info('[devoted] attraction of {} towards {} was missing; recalculated by the game'.format(a, b))
        except Exception:
            game.warn_once('dv_keep_pair', '[devoted] could not restore attraction between the pair')
    return restored


def _forbidden(actor_id, target_id):
    m = block.devoted_map()
    return actor_id in m and m[actor_id] != target_id and block.module_enabled()


try:
    from relationships.attraction_tuning import AttractionService
    from simkit_core.injector import inject_method

    @inject_method(AttractionService, '_update_attraction_value')
    def _update_attraction_value(original, self, actor_sim_id, target_sim_id, *args, **kwargs):
        result = original(self, actor_sim_id, target_sim_id, *args, **kwargs)
        try:
            if _forbidden(actor_sim_id, target_sim_id):
                cap(actor_sim_id, target_sim_id)
        except Exception:
            game.warn_once('dv_attr_hook', '[devoted] attraction check failed')
        return result
except Exception:
    pass   # no Lovestruck: there is no attraction to keep neutral
