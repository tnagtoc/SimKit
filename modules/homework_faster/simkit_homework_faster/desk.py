"""Prefer a matching desk and chair for homework (优先使用配套书桌椅完成作业).

Only the game's homework interactions are hooked (install(), on zone load), never every interaction in the
game. When a Sim starts plain homework (the interaction's target is the homework item), we tell the game which
seats we would like it to use: every chair that stands next to a desk on the lot, plus those desks. The game's
own seat choice (posture scoring) gives a bonus to an interaction's preferred objects
(InteractionContext.preferred_objects), so the Sim walks to a free desk set when there is one; when there is
none, or every set is in use, the game chooses as it normally does. Nothing is forced and nothing is cancelled.

Homework that needs no desk or uses a special prop is left alone: interactions whose target is not the
homework item (computer, easel, project object ...) and names with any of SPECIAL_WORDS.
"""
from simkit_core import game, log, registry
from simkit_homework_faster import config
from simkit_homework_faster.speed import MODULE_ID, _name, is_homework_interaction, is_homework_object

DESK_WORDS = ('desk',)
CHAIR_WORDS = ('chair',)
NOT_DESK_CHAIR = ('armchair', 'living', 'lounge', 'highchair', 'high_chair', 'rocking', 'sofa', 'loveseat', 'bench')
SPECIAL_WORDS = ('project', 'presentation', 'termpaper', 'term_paper', 'computer', 'laptop', 'research',
                 'diorama', 'volcano', 'rocket', 'poster', 'model', 'easel', 'chemistry', 'telescope')
PAIR_DISTANCE = 1.5   # metres: a chair this close to a desk belongs to it

_logged = set()


def is_desk(obj):
    n = _name(obj)
    return any(w in n for w in DESK_WORDS) and not any(w in n for w in CHAIR_WORDS)   # "chairDesk" is a chair


def is_desk_chair(obj):
    n = _name(obj)
    return any(w in n for w in CHAIR_WORDS) and not any(w in n for w in NOT_DESK_CHAIR)


def _level(obj):
    try:
        return getattr(obj, 'level', None)
    except Exception:
        return None


def is_special(si):
    names = [game.affordance_name(getattr(si, 'affordance', None)).lower(), _name(getattr(si, 'target', None))]
    return any(w in n for n in names for w in SPECIAL_WORDS)


def desk_sets(objects):
    """Chairs that stand next to a desk (same floor, within PAIR_DISTANCE), and those desks."""
    desks = [o for o in objects if is_desk(o)]
    chairs = [o for o in objects if is_desk_chair(o)]
    out_chairs, out_desks = [], []
    for c in chairs:
        for d in desks:
            if _level(c) == _level(d) and game.distance(c, d) <= PAIR_DISTANCE:
                out_chairs.append(c)
                if d not in out_desks:
                    out_desks.append(d)
                break
    return out_chairs + out_desks


def wanted(si):
    if not registry.is_module_enabled(MODULE_ID) or not config.prefer_desk():
        return False
    if not is_homework_interaction(si) or not is_homework_object(getattr(si, 'target', None)):
        return False
    return not is_special(si)


def apply(si):
    if not wanted(si):
        return False
    objs = desk_sets(game.lot_objects())
    if not objs:
        return False
    si.add_preferred_objects(objs)
    if 'applied' not in _logged:
        _logged.add('applied')
        log.info('[homework_faster] homework prefers desk sets ({} objects on this lot)'.format(len(objs)))
    return True


def _wrap_init(cls):
    orig = cls.__init__

    def __init__(self, *args, **kwargs):
        orig(self, *args, **kwargs)
        try:
            apply(self)
        except Exception:
            game.warn_once('hw_desk', '[homework_faster] desk preference failed')

    cls.__init__ = __init__
    cls._simkit_desk = True


def install(classes=None):
    """Hook only the game's homework interactions (not every interaction in the game): their construction adds
    the desk-set preference. Called on zone load; classes already hooked are skipped. Returns how many were hooked."""
    if classes is None:
        try:
            import services
            import sims4.resources
            from interactions.base.super_interaction import SuperInteraction
            mgr = services.get_instance_manager(sims4.resources.Types.INTERACTION)
            classes = [t for t in mgr.types.values() if isinstance(t, type) and issubclass(t, SuperInteraction)]
        except Exception:
            game.warn_once('hw_desk_install', '[homework_faster] could not look up homework interactions')
            return 0
    n = 0
    for cls in classes:
        try:
            if 'homework' not in game.affordance_name(cls).lower() or '_simkit_desk' in cls.__dict__:
                continue
            _wrap_init(cls)
            n += 1
        except Exception:
            continue
    if n and 'installed' not in _logged:
        _logged.add('installed')
        log.info('[homework_faster] desk preference hooked {} homework interaction(s)'.format(n))
    return n
