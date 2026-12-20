"""Loads and saves SimSchedules_config.json (lives next to the .ts4script)."""
import copy
import json
import os

from simkit_core import paths

# Clean, separated keywords:
# - 'eat' ONLY matches eating / grabbing prepared food & leftovers (NEVER quick meals/snacks).
# - 'cook' matches recipe cooking / baking / grilling / kitchen appliances.
# - 'quick' matches quick meals / snacks (yogurt, cereal, microwave meals, cooler/minifridge snacks).
KEYWORDS = {
    'sleep': ['sleep', 'nap'],
    'shower': ['take shower', 'shower', 'take bath', 'bath', 'bathe', 'bathtub'],
    'eat': [
        'generic consume food', 'consume food', 'grab serving', 'grab plate',
        'generic food grab', 'waffle maker grab', 'wafflemaker grab',
        'grab leftovers', 'get leftovers', 'leftovers',
        'food eat', 'eat', 'consume',
    ],
    'cook': [
        'cook', 'bake', 'grill', 'prepare food', 'make meal', 'make food',
        'start crafting', 'oven', 'microwave', 'cauldron', 'barbecue', 'bbq', 'roast',
    ],
    'quick': [
        'quick meal', 'quickmeal', 'grab snack', 'grab quick', 'have quick',
        'grab lunch', 'snack', 'yogurt', 'cereal', 'microwave',
        'cooler grab', 'minifridge', 'mini fridge', 'lunchbox', 'sack lunch',
    ],
    'homework': ['homework'],
    'work': ['work from home', 'work on assignment', 'freelance', 'do work', 'go to work'],
    'exclude': [
        'repair', 'clean', 'upgrade', 'unclog', 'inspect', 'examine',
        'woohoo', 'try for baby', 'with', 'other', 'make bed', 'sell', 'buy',
        'tuck', 'watch', 'view', 'check', 'pet', 'dog', 'cat', 'horse',
        'livestock', 'cow', 'chicken', 'bird', 'fish', 'plant', 'reset',
        'stop', 'cancel', 'put away', 'pack', 'help', 'ask', 'teach',
        'throw away', 'clear', 'serve', 'call to meal', 'drink', 'tea',
        'coffee', 'wash dish', 'washdish', 'social', 'socials', 'discuss',
        'argument', 'complain', 'enthuse', 'sabotage', 'prank', 'foodfight',
        'food fight', 'atwork', 'at work', 'picker', 'dumpster', 'snort',
        'robber', 'armed', 'play', 'spoil', 'to inventory', 'in inventory',
    ],
}

# Stale overly-broad words from old config versions that caused bugs/false positives.
_STALE_EAT_WORDS = {'food', 'snack', 'quick meal', 'quickmeal', 'grab snack'}
_STALE_COOK_WORDS = {'stove'}

TASKS = ('sleep', 'eat', 'shower', 'work', 'homework')

DEFAULT_CONFIG = {
    '_help': [
        'Edit schedules easily with SimSchedules_Panel.exe (or click any Sim -> Sim Schedules in game).',
        'Changes saved to this file are hot-reloaded automatically while the game is running.',
        'autonomy: true = Sim decides (suggestion); false = required & autonomous blocked.',
        'Turning cooking autonomy OFF also blocks quick meals / snacks (e.g. yogurt) and stops forced eating from picking quick meals.',
    ],
    'config_version': 4,
    'settings': {
        'schedules_enabled': True,
        'check_every_sim_minutes': 1,
        'give_up_after_failed_attempts': 6,
        'menu_hotkey': 'ctrl+shift+m',
        'language': 'zh_cn',
        'eat_at_table': True,
        'sleep_in_bed': False,
    },
    'schedules': [],
    'keywords': KEYWORDS,
}

_config = None
_last_mtime = None


def _merge(defaults, loaded):
    out = copy.deepcopy(defaults)
    for k, v in loaded.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
            continue
        out[k] = v
    return out


def _sanitize_keywords(cfg):
    """Ensure keywords contain clean defaults and remove stale v3 entries that broke eat/cook."""
    changed = False
    kws = cfg.setdefault('keywords', {})
    ver = int(cfg.get('config_version') or 1)
    if ver < 4:
        # Reset keywords to clean v4 defaults so old broad words ('food', 'snack' in eat, 'stove' in cook) are removed.
        cfg['keywords'] = copy.deepcopy(KEYWORDS)
        cfg['config_version'] = 4
        return True
    for cat, words in KEYWORDS.items():
        cur = kws.get(cat)
        if not isinstance(cur, list):
            kws[cat] = list(words)
            changed = True
            continue
        if cat == 'eat':
            cleaned = [w for w in cur if str(w).lower() not in _STALE_EAT_WORDS]
            if len(cleaned) != len(cur):
                kws[cat] = cur = cleaned
                changed = True
        elif cat == 'cook':
            cleaned = [w for w in cur if str(w).lower() not in _STALE_COOK_WORDS]
            if len(cleaned) != len(cur):
                kws[cat] = cur = cleaned
                changed = True
        for w in words:
            if w not in cur:
                cur.append(w)
                changed = True
    return changed


def config_path():
    return paths.module_config_path('Schedules')


def disk_mtime():
    try:
        return os.path.getmtime(config_path())
    except OSError:
        return None


def has_disk_changed():
    mt = disk_mtime()
    return mt is not None and mt != _last_mtime   # also when the file did not exist at the last load


def load():
    """Read SimKit_Schedules_config.json (auto-migrates legacy SimSchedules_config.json if present)."""
    global _config, _last_mtime
    path = config_path()
    legacy = os.path.join(paths.mod_dir(), 'SimSchedules_config.json')
    if not os.path.exists(path) and os.path.exists(legacy):
        try:
            import shutil
            shutil.copy2(legacy, path)
        except Exception:
            pass
    err = None
    if not os.path.exists(path):
        _config = copy.deepcopy(DEFAULT_CONFIG)
        save()
    else:
        try:
            with open(path, 'r', encoding='utf-8') as f:
                loaded = json.load(f)
            loaded.pop('_help', None)
            _config = _merge(DEFAULT_CONFIG, loaded)
            from simkit_schedules import store
            migrated = store.migrate(_config)
            sanitized = _sanitize_keywords(_config)
            if migrated or sanitized:
                if migrated:
                    import shutil
                    try:
                        shutil.copy(path, path.replace('.json', '_old_version.json'))
                    except Exception:
                        pass
                save()
            else:
                _last_mtime = disk_mtime()
        except Exception as e:
            err = 'Could not read {}: {}'.format(os.path.basename(path), e)
            _last_mtime = disk_mtime()   # a fixed file (new time stamp) is read again
            if _config is None:
                _config = copy.deepcopy(DEFAULT_CONFIG)
    return _config, err


def get():
    if _config is None:
        load()
    return _config


def save():
    global _last_mtime
    path = config_path()
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(get(), f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)
    _last_mtime = disk_mtime()


def settings():
    return get()['settings']
