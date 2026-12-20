"""Bed units for the schedules module.

A bunk bed is one game object whose parts (top and bottom bunk) are two separate beds. Everything that decides
who may sleep where (free beds, claims, bed ownership, the bed-sharing rule) works on "bed units": a bunk part on
its own for bunk beds, the whole object for every other bed. So two Sims in the top and bottom bunk never count
as sharing a bed, and each owns their own bunk.
"""
from simkit_core import game


def _names(obj):
    out = []
    try:
        out.append(type(obj).__name__)
    except Exception:
        pass
    try:
        n = getattr(getattr(obj, 'definition', None), 'name', None)
        if n:
            out.append(str(n))
    except Exception:
        pass
    return ' '.join(out).lower()


def is_bunk(obj):
    return obj is not None and 'bunk' in _names(obj) and bool(getattr(obj, 'parts', None))


def bed_units(obj):
    """The beds inside this object: its parts for a bunk bed, otherwise the object itself."""
    if is_bunk(obj):
        return list(obj.parts)
    return [obj]


def bed_unit(target):
    """The bed a sleep target belongs to. For a bunk bed: the part itself, or None when the whole bunk object is
    the target (which bunk is not known yet)."""
    if target is None:
        return None
    owner = getattr(target, 'part_owner', None) or target
    if is_bunk(owner):
        return None if target is owner else target
    return owner


def unit_for_sim(sim, owner):
    """The bunk part this Sim is lying in (from their posture), if any."""
    for tgt in game._posture_targets(sim):
        if tgt is not owner and (getattr(tgt, 'part_owner', None) or tgt) is owner:
            return tgt
    return None


def unit_exists(unit_id):
    for obj in game.lot_objects():
        for u in bed_units(obj):
            if getattr(u, 'id', None) == unit_id:
                return True
    return False
