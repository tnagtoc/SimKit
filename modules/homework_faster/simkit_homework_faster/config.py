"""Config for Finish Homework Faster: the homework speed (1x-10x in 0.5x steps) and whether homework prefers a desk set."""
import json
import os

from simkit_core import log, paths

MODULE_ID = 'homework_faster'
MIN_SPEED = 1.0
MAX_SPEED = 10.0

DEFAULT_CONFIG = {
    'speed': 1.0,
    'prefer_desk': True,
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


def clamp_speed(val):
    """Any value -> 1.0..10.0, rounded to the nearest 0.5."""
    try:
        v = float(val)
    except Exception:
        return MIN_SPEED
    if v != v:  # NaN
        return MIN_SPEED
    v = max(MIN_SPEED, min(MAX_SPEED, v))
    return round(v * 2.0) / 2.0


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
            log.info('[homework_faster] config read warning: {}'.format(exc))
    else:
        try:
            tmp = p + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, p)
        except Exception:
            pass
    data['speed'] = clamp_speed(data.get('speed', 1.0))
    _cfg = data
    _mtime = _disk_mtime()
    log.info('[homework_faster] homework speed {}x'.format(data['speed']))
    return _cfg


def get():
    if _cfg is None:
        return load()
    return _cfg


def speed():
    return get().get('speed', 1.0)


def prefer_desk():
    return bool(get().get('prefer_desk', True))


def has_disk_changed():
    mt = _disk_mtime()
    return mt is not None and mt != _mtime   # also when the file did not exist at the last load
