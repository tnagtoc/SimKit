"""Which files the things on a Sim come from: all outfits, face, skin tone and body."""


def _numbers(value, depth=0):
    """Every number inside a saved game message."""
    if isinstance(value, int):
        yield value
    elif depth < 8:
        if hasattr(value, 'ListFields'):
            for _, v in value.ListFields():
                yield from _numbers(v, depth + 1)
        elif not isinstance(value, (str, bytes, float)) and hasattr(value, '__iter__'):
            for v in value:
                yield from _numbers(v, depth + 1)


def _message(value, module, name):
    if isinstance(value, bytes):
        try:
            import importlib
            msg = getattr(importlib.import_module('protocolbuffers.' + module), name)()
            msg.MergeFromString(value)
            return msg
        except Exception:
            return None
    return value


def part_ids(sim_info):
    ids = []
    try:
        for _, outfits in sim_info.get_all_outfits():
            for outfit in outfits:
                ids.extend(outfit.part_ids)
    except Exception:
        from simkit_core import game
        game.warn_once('cc_outfits', '[cc_manager] could not read the outfits')
    for get in (lambda: sim_info.skin_tone,
                lambda: _message(sim_info.genetic_data, 'Outfits_pb2', 'GeneticData'),
                lambda: _message(sim_info.facial_attributes, 'PersistenceBlobs_pb2', 'BlobSimFacialCustomizationData')):
        try:
            ids.extend(_numbers(get()))
        except Exception:
            pass
    return list(dict.fromkeys(ids))


def files_on(sim_info, library):
    """[(path inside Mods, the worn part)], each file once."""
    out = {}
    for i in part_ids(sim_info):
        for rel in library.by_id.get(i, ()):
            if rel in library.files:
                out.setdefault(rel, i)
    return list(out.items())
