"""Config loader & hot-reload watcher for SimKit Better Baby Care module."""
import json
import os

from simkit_core import log, paths

MODULE_ID = 'baby_care'

DEFAULT_CONFIG = {
    'enabled': True,
    'need_threshold': 20,
    'bath_after_diaper_threshold': 50,
    'baby_food_chance': 50,
    'check_every_sim_minutes': 2,
}

_cfg = None
_mtime = None


def config_path():
    return paths.module_config_path(MODULE_ID)


def _disk_mtime():
    p = config_path()
    try:
        return os.path.getmtime(p) if os.path.exists(p) else None
    except OSError:
        return None


def _clamp_int(val, lo, hi, default):
    try:
        v = int(val)
    except Exception:
        return default
    return max(lo, min(hi, v))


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
            log.info('[baby_care] config read warning: {}'.format(exc))
    else:
        try:
            tmp = p + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, p)
        except Exception:
            pass

    data['enabled'] = bool(data.get('enabled', True))
    data['need_threshold'] = _clamp_int(data.get('need_threshold', 20), 5, 80, 20)
    data['bath_after_diaper_threshold'] = _clamp_int(data.get('bath_after_diaper_threshold', 50), 10, 95, 50)
    data['baby_food_chance'] = _clamp_int(data.get('baby_food_chance', 50), 0, 100, 50)
    data['check_every_sim_minutes'] = _clamp_int(data.get('check_every_sim_minutes', 2), 1, 30, 2)

    _cfg = data
    _mtime = _disk_mtime()
    return _cfg


def get():
    if _cfg is None:
        return load()
    return _cfg


def has_disk_changed():
    mt = _disk_mtime()
    return mt is not None and _mtime is not None and mt != _mtime
