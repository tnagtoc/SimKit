"""Activity setting: make eating SuperInteractions prefer dining tables.

The game scores a seat by its surface's preference tag when it has one (a chair at a table -> the table's tag) and
by the seat's own tag only when it has no surface (posture_scoring: goal_surface_target first, else goal_body_target).
So only the DINING_TABLE tag gets the bonus: also boosting SEATING_DINING gave a lone dining chair far away the same
bonus as a seat at the table, and the closer lone chair won. Turning the setting off restores the original tuning.
"""
import services
import sims4.resources

from simkit_core import log

_classes = None
_orig = {}

_TARGET_NAMES = (
    'generic_consume_food',
    'generic_consume_food_toddler',
    'Food_Eat_Active',
    'Food_Eat_Passive',
)


def _find_classes():
    global _classes
    if _classes is not None:
        return _classes
    found = []
    try:
        mgr = services.get_instance_manager(sims4.resources.Types.INTERACTION)
        for t in mgr.types.values():
            try:
                if getattr(t, '__name__', '') in _TARGET_NAMES and t not in found:
                    found.append(t)
                    if len(found) == len(_TARGET_NAMES):
                        break
            except Exception:
                continue
    except Exception as exc:
        log.error('eat_table lookup failed: {}'.format(exc))
    _classes = found
    log.info('eat_at_table found {} interaction class(es): {}'.format(
        len(found), ', '.join(getattr(c, '__name__', '?') for c in found)))
    return found


def apply(enabled):
    if _classes is None and not _find_classes():
        return
    try:
        from postures import PostureTransitionTargetPreferenceTag as Tag
        table = Tag.DINING_TABLE
    except Exception:
        try:
            from postures.posture_graph import PostureTransitionTargetPreferenceTag as Tag
            table = Tag.DINING_TABLE
        except Exception as exc:
            log.error('eat_table tags failed: {}'.format(exc))
            return
    for cls in list(_classes):
        try:
            if not hasattr(cls, 'posture_target_preference'):
                continue
            if cls not in _orig:
                cur = getattr(cls, 'posture_target_preference', None)
                _orig[cls] = dict(cur) if hasattr(cur, 'items') else {}
            base = dict(_orig[cls])
            if enabled:
                base[table] = 999   # seats at a dining table only (see the note at the top)
            try:
                from _sims4_collections import frozendict
                cls.posture_target_preference = frozendict(base) if base else frozendict()
            except Exception:
                cls.posture_target_preference = base if base else None
        except Exception as exc:
            log.error('eat_table apply failed: {}'.format(exc))
    log.info('eat_at_table setting applied: {}'.format(bool(enabled)))
