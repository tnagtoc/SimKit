"""Shared module registry and hub config manager for SimKit."""
import json
import os

from simkit_core import log, paths

CORE_VERSION = '1.0.1'

DEFAULT_HUB = {
    'menu_hotkey': 'ctrl+shift+m',
    'language': 'zh_cn',
    'disabled_modules': [],
    'catalog_urls': [
        'https://github.com/tnagtoc/SimKit/releases/latest/download/catalog.json',
        'https://raw.githubusercontent.com/tnagtoc/SimKit/main/catalog.json',
        'https://cdn.jsdelivr.net/gh/tnagtoc/SimKit@main/catalog.json',
    ],
    'download_proxy': '',
}

_hub = None
_hub_mtime = None
_modules = {}  # mod_id -> dict
_sim_claims = {}  # sim_id -> {'mod_id': str, 'priority': int, 'reason': str, 'target_id': int|None}
_zone_loaded = False


def claim_sim(mod_id, sim_id, priority=100, reason='', target_id=None):
    """Reserve a Sim for a higher-priority module (e.g. baby_care priority=100 > schedules priority=50)."""
    if sim_id is None:
        return
    cur = _sim_claims.get(sim_id)
    if cur is not None and cur['mod_id'] != mod_id and is_module_enabled(cur['mod_id']):
        if cur.get('priority', 0) > priority:
            return
    _sim_claims[sim_id] = {
        'mod_id': mod_id,
        'priority': int(priority),
        'reason': reason or '',
        'target_id': target_id,
    }


def release_sim(mod_id, sim_id=None):
    """Release a single Sim claim or all claims held by mod_id."""
    if sim_id is not None:
        cur = _sim_claims.get(sim_id)
        if cur is not None and cur.get('mod_id') == mod_id:
            del _sim_claims[sim_id]
        return
    for sid in list(_sim_claims):
        if _sim_claims[sid].get('mod_id') == mod_id:
            del _sim_claims[sid]


def sim_claim(sim_id):
    """Return active claim dict for sim_id if its owning module is enabled, else None."""
    cur = _sim_claims.get(sim_id)
    if cur is None:
        return None
    if not is_module_enabled(cur['mod_id']):
        del _sim_claims[sim_id]
        return None
    return cur


def is_sim_claimed(sim_id, min_priority=1, exclude_mod=None):
    """True when sim_id is actively claimed by an enabled module with priority >= min_priority."""
    cur = sim_claim(sim_id)
    if cur is None:
        return False
    if exclude_mod is not None and cur['mod_id'] == exclude_mod:
        return False
    return cur.get('priority', 0) >= min_priority


def is_target_claimed(target_id, exclude_mod=None):
    """True when target_id (e.g. an infant/toddler) is already being cared for by another enabled module."""
    if target_id is None:
        return False
    for sid in list(_sim_claims):
        cur = sim_claim(sid)
        if cur is None:
            continue
        if exclude_mod is not None and cur['mod_id'] == exclude_mod:
            continue
        if cur.get('target_id') == target_id:
            return True
    return False


def clear_all_claims():
    _sim_claims.clear()


def hub_config():
    global _hub, _hub_mtime
    if _hub is None:
        reload_hub()
    return _hub


def _disk_mtime():
    try:
        return os.path.getmtime(paths.hub_config_path())
    except OSError:
        return None


def reload_hub():
    global _hub, _hub_mtime
    p = paths.hub_config_path()
    data = dict(DEFAULT_HUB)
    if os.path.exists(p):
        try:
            with open(p, 'r', encoding='utf-8') as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                data.update(loaded)
        except Exception as exc:
            log.info('hub config read warning: {}'.format(exc))
    else:
        try:
            tmp = p + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, p)
        except Exception:
            pass
    _hub = data
    _hub_mtime = _disk_mtime()
    return _hub


def is_module_enabled(mod_id):
    disabled = set(hub_config().get('disabled_modules') or [])
    return mod_id not in disabled


def register_module(mod_id, name, version, on_zone_load=None, on_poll=None,
                    get_live_sim_state=None, on_set_enabled=None):
    """Called by each SimKit_*.ts4script module at import time."""
    entry = {
        'id': mod_id,
        'name': name,
        'version': version,
        'on_zone_load': on_zone_load,
        'on_poll': on_poll,
        'get_live_sim_state': get_live_sim_state,
        'on_set_enabled': on_set_enabled,
        'last_enabled': is_module_enabled(mod_id),
    }
    _modules[mod_id] = entry
    log.info('registered SimKit module: {} v{}'.format(mod_id, version))
    if _zone_loaded and on_zone_load and entry['last_enabled']:
        try:
            on_zone_load()
        except Exception:
            log.error('late zone_load failed for module {}'.format(mod_id))


def loaded_modules_summary():
    return [
        {
            'id': m['id'],
            'name': m['name'],
            'version': m['version'],
            'enabled': is_module_enabled(m['id']),
        }
        for m in sorted(_modules.values(), key=lambda x: x['id'])
    ]


def iter_modules():
    return list(_modules.values())


def on_zone_loaded():
    global _zone_loaded
    _zone_loaded = True
    clear_all_claims()
    reload_hub()
    for m in list(_modules.values()):
        en = is_module_enabled(m['id'])
        m['last_enabled'] = en
        if en and m['on_zone_load']:
            try:
                m['on_zone_load']()
            except Exception:
                log.error('module {} failed on zone load'.format(m['id']))
        elif not en and m['on_set_enabled']:
            try:
                m['on_set_enabled'](False)
            except Exception:
                log.error('module {} failed disabling on zone load'.format(m['id']))


def poll_all():
    """Called once per real second (even while paused) to hot-reload hub & module configs."""
    mt = _disk_mtime()
    hub_changed = (mt is not None and _hub_mtime is not None and mt != _hub_mtime)
    if hub_changed:
        log.info('SimKit_hub.json changed on disk; reloading')
        reload_hub()
        try:
            from simkit_core import hotkey
            hotkey.HOTKEY.configure()
        except Exception:
            pass
        for m in list(_modules.values()):
            en = is_module_enabled(m['id'])
            if en != m['last_enabled']:
                m['last_enabled'] = en
                if not en:
                    release_sim(m['id'])
                log.info('module {} {}'.format(m['id'], 'enabled' if en else 'disabled'))
                if m['on_set_enabled']:
                    try:
                        m['on_set_enabled'](en)
                    except Exception:
                        log.error('module {} on_set_enabled failed'.format(m['id']))
                elif en and m['on_zone_load']:
                    try:
                        m['on_zone_load']()
                    except Exception:
                        log.error('module {} re-enable failed'.format(m['id']))

    for m in list(_modules.values()):
        if m['on_poll'] and is_module_enabled(m['id']):
            try:
                m['on_poll']()
            except Exception:
                log.error('module {} on_poll failed'.format(m['id']))

    try:
        from simkit_core import mod_bridge
        mod_bridge.poll_commands()
    except Exception:
        log.error('mod_bridge poll_commands failed')
