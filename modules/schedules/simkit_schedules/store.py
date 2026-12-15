"""Changes to the schedules in the config dict (no game imports). Enforces one schedule per Sim."""
from simkit_schedules.schedule import AUTONOMY_KINDS, TASK_ALIASES, norm_name, parse_days, parse_time, fmt_time

PRESET_NAMES = [
    'Adults', 'Kids', 'Teens', 'Toddlers', 'Elders', 'Young Adults', 'Day shift', 'Night shift',
    'Weekend', 'School days', 'Family',
]


def schedules(cfg):
    return cfg.setdefault('schedules', [])


def find(cfg, sid):
    for s in schedules(cfg):
        if s.get('id') == sid:
            return s
    raise KeyError('no schedule {}'.format(sid))


def by_number(cfg, number):
    """1-based position as shown in lists."""
    lst = schedules(cfg)
    n = int(number)
    if not 1 <= n <= len(lst):
        raise KeyError('there is no schedule #{}'.format(number))
    return lst[n - 1]


def _new_id(cfg):
    return max([s.get('id', 0) for s in schedules(cfg)] + [0]) + 1


def name_taken(cfg, name, except_id=None):
    return any(norm_name(s.get('name', '')) == norm_name(name) and s.get('id') != except_id for s in schedules(cfg))


def unique_name(cfg, name, except_id=None):
    base = name
    n = 2
    out = name
    while name_taken(cfg, out, except_id):
        out = '{} {}'.format(base, n)
        n += 1
    return out


def free_names(cfg):
    names = [n for n in PRESET_NAMES if not name_taken(cfg, n)]
    k = 1
    while len(names) < len(PRESET_NAMES) + 3:
        n = 'Schedule {}'.format(k)
        if not name_taken(cfg, n):
            names.append(n)
        k += 1
    return names


def create(cfg, name):
    raw = {
        'id': _new_id(cfg),
        'name': unique_name(cfg, name),
        'enabled': True,
        'members': [],
        'autonomy': {k: True for k in AUTONOMY_KINDS},
        'blocks': [],
    }
    schedules(cfg).append(raw)
    return raw


def rename(cfg, sid, name):
    s = find(cfg, sid)
    s['name'] = unique_name(cfg, name, except_id=sid)
    return s['name']


def delete(cfg, sid):
    """Members become unassigned."""
    cfg['schedules'] = [s for s in schedules(cfg) if s.get('id') != sid]


def set_enabled(cfg, sid, on):
    find(cfg, sid)['enabled'] = bool(on)


def _member_matches(m, sim_id, name):
    if isinstance(m, str):
        m = {'name': m}
    if sim_id is not None and m.get('id') == sim_id:
        return True
    return m.get('id') is None and name is not None and norm_name(m.get('name', '')) == norm_name(name)


def schedule_of(cfg, sim_id, name=None):
    for s in schedules(cfg):
        if any(_member_matches(m, sim_id, name) for m in s.get('members', [])):
            return s
    return None


def add_member(cfg, sid, sim_id, name):
    """Add a Sim to the schedule. A Sim may be in several schedules."""
    target = find(cfg, sid)
    members = target.setdefault('members', [])
    if any(_member_matches(m, sim_id, name) for m in members):
        return None
    members.append({'id': sim_id, 'name': name})
    return None


def remove_member(cfg, sid, sim_id, name=None):
    s = find(cfg, sid)
    s['members'] = [m for m in s.get('members', []) if not _member_matches(m, sim_id, name)]


def fill_member_id(cfg, sim_id, name):
    """A member typed in by name only gets their in-game id once seen. Returns True if changed."""
    changed = False
    for s in schedules(cfg):
        for i, m in enumerate(s.get('members', [])):
            if isinstance(m, str):
                s['members'][i] = m = {'name': m}
            if m.get('id') is None and norm_name(m.get('name', '')) == norm_name(name):
                m['id'] = sim_id
                changed = True
    return changed


def make_block(task, start, end, days=None):
    t = TASK_ALIASES.get(str(task).lower())
    if not t:
        raise ValueError('unknown activity "{}" (use sleep, eat, shower, work, homework)'.format(task))
    raw = {'task': t, 'start': fmt_time(parse_time(start)), 'end': fmt_time(parse_time(end))}
    if days not in (None, '', 'everyday'):
        parse_days(days)
        raw['days'] = days
    return raw


def add_block(cfg, sid, raw_block):
    find(cfg, sid).setdefault('blocks', []).append(raw_block)


def remove_block(cfg, sid, index):
    blocks = find(cfg, sid).get('blocks', [])
    if not 0 <= index < len(blocks):
        raise KeyError('there is no activity #{}'.format(index + 1))
    blocks.pop(index)


def set_autonomy(cfg, sid, kinds_on):
    s = find(cfg, sid)
    d = {k: k in kinds_on for k in AUTONOMY_KINDS}
    d['carry_over'] = 'carry_over' in kinds_on
    d['required_carry'] = 'required_carry' in kinds_on
    s['autonomy'] = d


OLD_AUTONOMY = {
    'eating': 'disable_autonomous_eating',
    'sleeping': 'disable_autonomous_sleeping',
    'showering': 'disable_autonomous_showering',
    'cooking': 'disable_autonomous_cooking',
}
OLD_SETTINGS = list(OLD_AUTONOMY.values()) + ['autonomy_rules_apply_to', 'all_sims_means']


def _migrate_v1(cfg):
    """Turn the old flat list ('sims', 'task', 'start', ...) into schedules."""
    old = [e for e in cfg.get('schedules', []) if isinstance(e, dict) and 'task' in e and 'blocks' not in e]
    settings = cfg.setdefault('settings', {})
    old_auto = {k for k, key in OLD_AUTONOMY.items() if settings.get(key)} | {'carry_over'}
    if not old and not any(k in settings for k in OLD_SETTINGS):
        return False
    keep = [e for e in cfg.get('schedules', []) if e not in old]
    cfg['schedules'] = keep

    def block_of(e):
        return {k: e[k] for k in ('task', 'start', 'end', 'days', 'enabled') if k in e}

    general = [block_of(e) for e in old if not isinstance(e.get('sims'), list) and norm_name(e.get('sims', 'all')) in ('all', 'everyone', 'household')]
    named = {}
    display = {}
    for e in old:
        sims = e.get('sims')
        if isinstance(sims, str) and norm_name(sims) in ('all', 'everyone', 'household'):
            continue
        if isinstance(sims, str):
            sims = sims.split(',')
        for n in sims or []:
            if norm_name(n):
                named.setdefault(norm_name(n), []).append(block_of(e))
                display[norm_name(n)] = ' '.join(str(n).replace('_', ' ').split())
    groups = {}
    for n, blocks in named.items():
        groups.setdefault(repr(blocks), (blocks, []))[1].append(n)
    for blocks, names in groups.values():
        title = display[names[0]] if len(names) == 1 else 'Schedule'
        s = create(cfg, title)
        s['blocks'] = [dict(b) for b in blocks] + [dict(b) for b in general]
        s['members'] = [{'name': display[n]} for n in sorted(names)]
        set_autonomy(cfg, s['id'], old_auto)
    if general:
        s = create(cfg, 'Household')
        s['blocks'] = [dict(b) for b in general]
        set_autonomy(cfg, s['id'], old_auto)
    for k in OLD_SETTINGS:
        settings.pop(k, None)
    return True


def migrate(cfg):
    """Bring old configs to version 3. Returns True if changed."""
    changed = False
    version = int(cfg.get('config_version') or 1)
    if version < 2 and _migrate_v1(cfg):
        version = 2
        changed = True
    if version < 3:
        for s in schedules(cfg):
            old = s.get('autonomy') or {}
            if not isinstance(old, dict):
                old = {}
            new = {}
            for k in ('eating', 'sleeping', 'showering', 'cooking'):
                new[k] = not bool(old.get(k, False))
            for k in ('working', 'homework'):
                new[k] = bool(old.get(k, True))
            new['carry_over'] = True
            new['required_carry'] = False
            s['autonomy'] = new
            s.pop('default', None)
        cfg['config_version'] = 3
        changed = True
    return changed
