"""Bed units for the schedules module.

In the game a bunk bed is two stacked single beds, each its own object (the upper one is a "BunkBed_Top" object).
Each bed object is one bed. Its parts (the spot to lie in, the edge to sit on) are never separate beds: the
sleep interaction is pushed on the whole object and the game picks the spot.
"""
from simkit_core import game


def bed_units(obj):
    """The beds inside this object: always the object itself."""
    return [obj]


def bed_unit(target):
    """The bed a sleep target belongs to: the object that owns the part."""
    if target is None:
        return None
    return getattr(target, 'part_owner', None) or target


def unit_exists(unit_id):
    for obj in game.lot_objects():
        if getattr(obj, 'id', None) == unit_id:
            return True
    return False
