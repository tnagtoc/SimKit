"""Settings: how much romance / friendship one finished WW encounter adds (0-50 each)."""
import json
import os

from simkit_core import log, paths

MODULE_ID = 'ww_relationship'
DEFAULT_CONFIG = {'romance_gain': 10, 'friendship_gain': 5}

_cfg = None
_mtime = None


def config_path():
    return paths.module_config_path(MODULE_ID)


def _disk_mtime():
    try:
        p = config_path()
        return os.path.getmtime(p) if os.path.exists(p) else None
    except OSError:
        return None


def clamp_gain(val, default):
    try:
        v = float(val)
    except Exception:
        return float(default)
    if v != v:
        return float(default)
    return max(0.0, min(50.0, v))


def load():
    global _cfg, _mtime
    data = dict(DEFAULT_CONFIG)
    p = config_path()
    if os.path.exists(p):
        try:
            with open(p, 'r', encoding='utf-8') as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                data.update(raw)
        except Exception as exc:
            log.info('[ww_relationship] config read warning: {}'.format(exc))
    else:
        try:
            tmp = p + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, p)
        except Exception:
            pass
    data['romance_gain'] = clamp_gain(data.get('romance_gain'), 10)
    data['friendship_gain'] = clamp_gain(data.get('friendship_gain'), 5)
    _cfg = data
    _mtime = _disk_mtime()
    return _cfg


def get():
    if _cfg is None:
        return load()
    return _cfg


def has_disk_changed():
    mt = _disk_mtime()
    return mt is not None and mt != _mtime   # also when the file did not exist at the last load
