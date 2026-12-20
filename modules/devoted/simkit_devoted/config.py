"""Devoted Partner settings (written by the panel) and the module's own state file (written only here)."""
import json
import os

from simkit_core import log, paths

MODULE_ID = 'devoted'

_cfg = None
_mtime = None


def config_path():
    return paths.module_config_path(MODULE_ID)


def state_path():
    return os.path.join(paths.mod_dir(), 'SimKit_devoted_state.json')


def view_path():
    """Rows the settings page shows under each pair (written here, read by the panel)."""
    return os.path.join(paths.mod_dir(), 'SimKit_devoted_view.json')


def mini_path():
    return os.path.join(paths.mod_dir(), 'SimKit_mini_devoted.json')


def _disk_mtime():
    try:
        p = config_path()
        return os.path.getmtime(p) if os.path.exists(p) else None
    except OSError:
        return None


def _sim_ref(raw):
    if not isinstance(raw, dict):
        return None
    try:
        sid = int(raw.get('id'))
    except Exception:
        return None
    return {'id': sid, 'name': str(raw.get('name') or '')}


def parse_pairs(raw_pairs):
    """[(devoted_ref, object_ref)]: valid pairs only, one pair per devoted Sim, never a Sim with themself."""
    out = []
    seen = set()
    for p in raw_pairs or []:
        if not isinstance(p, dict):
            continue
        d = _sim_ref(p.get('devoted'))
        o = _sim_ref(p.get('object'))
        if d is None or o is None or d['id'] == o['id'] or d['id'] in seen:
            continue
        seen.add(d['id'])
        out.append((d, o))
    return out


def load():
    global _cfg, _mtime
    data = {'pairs': []}
    p = config_path()
    if os.path.exists(p):
        try:
            with open(p, 'r', encoding='utf-8') as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                data.update(raw)
        except Exception as exc:
            log.info('[devoted] config read warning: {}'.format(exc))
    data['pairs_parsed'] = parse_pairs(data.get('pairs'))
    _cfg = data
    _mtime = _disk_mtime()
    log.info('[devoted] {} devoted pair(s)'.format(len(data['pairs_parsed'])))
    return _cfg


def get():
    if _cfg is None:
        return load()
    return _cfg


def pairs():
    return get().get('pairs_parsed', [])


def has_disk_changed():
    """True when the settings file was written since the last load, including when it did not exist then."""
    mt = _disk_mtime()
    return mt is not None and mt != _mtime


def load_state():
    try:
        with open(state_path(), 'r', encoding='utf-8') as f:
            raw = json.load(f)
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def _write(path, data):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def save_state(state):
    try:
        _write(state_path(), state)
    except Exception:
        log.info('[devoted] could not save state')


def save_view(data):
    try:
        _write(view_path(), data)
    except Exception:
        pass


def save_mini(data):
    try:
        _write(mini_path(), data)
    except Exception:
        pass
