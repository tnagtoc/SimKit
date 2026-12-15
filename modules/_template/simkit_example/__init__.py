"""Template for creating a new pluggable SimKit module.

1. Copy modules/_template to modules/<your_module_id>
2. Edit module.json (set id, name, version, description, schema)
3. Implement your logic below and register with simkit_core.registry
4. Run `py build_and_deploy.py` — it automatically compiles, packages, and adds it to catalog.json!
"""
import json
import os

from simkit_core import log, paths, registry

MODULE_ID = 'example_addon'
MODULE_NAME = '示例扩展模块'
MODULE_VERSION = '1.0.0'

_cfg = {}
_mtime = None


def _cfg_path():
    return paths.module_config_path(MODULE_ID)


def _load_cfg():
    global _cfg, _mtime
    p = _cfg_path()
    if os.path.exists(p):
        try:
            with open(p, 'r', encoding='utf-8') as f:
                _cfg = json.load(f)
            _mtime = os.path.getmtime(p)
        except Exception:
            pass


def _on_zone_load():
    _load_cfg()
    log.info('[{}] zone loaded, config={}'.format(MODULE_ID, _cfg))


def _on_poll():
    p = _cfg_path()
    try:
        mt = os.path.getmtime(p) if os.path.exists(p) else None
    except OSError:
        mt = None
    if mt is not None and mt != _mtime:
        _load_cfg()
        log.info('[{}] config hot-reloaded'.format(MODULE_ID))


registry.register_module(
    mod_id=MODULE_ID,
    name=MODULE_NAME,
    version=MODULE_VERSION,
    on_zone_load=_on_zone_load,
    on_poll=_on_poll,
)
