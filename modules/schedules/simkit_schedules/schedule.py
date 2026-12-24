"""Pure schedule logic (no game imports) so it can be tested outside the game.

A schedule is a named group: members (Sims), activity blocks and autonomy switches.
Each Sim belongs to at most one schedule. A Sim that is in no schedule is free."""
import re

DAY_NAMES = ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat']
DAY_GROUPS = {
    'everyday': set(range(7)),
    'daily': set(range(7)),
    'all': set(range(7)),
    'weekdays': {1, 2, 3, 4, 5},
    'weekends': {0, 6},
    'weekend': {0, 6},
}
TASK_ALIASES = {
    'sleep': 'sleep', 'sleeping': 'sleep', 'bed': 'sleep',
    'eat': 'eat', 'eating': 'eat', 'meal': 'eat', 'food': 'eat',
    'shower': 'shower', 'showering': 'shower', 'bath': 'shower', 'bathe': 'shower',
    'work': 'work', 'working': 'work', 'job': 'work',
    'homework': 'homework', 'study': 'homework',
    'cooking': 'cooking', 'cook': 'cooking',
    'recreation': 'recreation', 'fun': 'recreation',
    'animals': 'animals',
    'exercise': 'exercise', 'workout': 'exercise',
}
TASKS = ('sleep', 'eat', 'shower', 'work', 'homework', 'cooking', 'recreation', 'animals', 'exercise')
# 'cooking' is the separate cooking + quick meals switch; 'cooking_task' follows the cooking blocks.
AUTONOMY_KINDS = ('eating', 'sleeping', 'showering', 'cooking', 'working', 'homework',
                  'cooking_task', 'recreation', 'animals', 'exercise')
AUTONOMY_CATEGORY = {
    'eating': 'eat',
    'sleeping': 'sleep',
    'showering': 'shower',
    'cooking': 'cook',
    'working': 'work',
    'homework': 'homework',
    'cooking_task': 'cooking',
    'recreation': 'recreation',
    'animals': 'animals',
    'exercise': 'exercise',
}
CATEGORY_KIND = {v: k for k, v in AUTONOMY_CATEGORY.items()}
TASK_KIND = {
    'sleep': 'sleeping',
    'eat': 'eating',
    'shower': 'showering',
    'work': 'working',
    'homework': 'homework',
    'cooking': 'cooking_task',
    'recreation': 'recreation',
    'animals': 'animals',
    'exercise': 'exercise',
}


def norm_name(s):
    return ' '.join(str(s).replace('_', ' ').lower().split())


def parse_time(s):
    """'22:00', '7:30', '7am', '10:15pm', '6' -> minutes since midnight."""
    t = str(s).strip().lower().replace(' ', '').replace('.', ':')
    m = re.fullmatch(r'(\d{1,2})(?::(\d{2}))?(am|pm)?', t)
    if not m:
        raise ValueError('bad time "{}" (use e.g. 22:00 or 7:30am)'.format(s))
    h = int(m.group(1))
    mi = int(m.group(2) or 0)
    ap = m.group(3)
    if mi > 59:
        raise ValueError('bad time "{}"'.format(s))
    if ap:
        if not 1 <= h <= 12:
            raise ValueError('bad time "{}"'.format(s))
        h = (h % 12 + 12) if ap == 'pm' else (h % 12)
    if h == 24 and mi == 0:
        h = 0
    if h > 23:
        raise ValueError('bad time "{}"'.format(s))
    return h * 60 + mi


def fmt_time(minutes):
    return '{:02d}:{:02d}'.format(minutes // 60, minutes % 60)


def parse_days(days):
    if days is None or days == '':
        return set(range(7))
    if isinstance(days, str):
        days = [d for d in re.split(r'[,\s]+', days) if d]
    out = set()
    for d in days:
        d = str(d).strip().lower()
        if d in DAY_GROUPS:
            out |= DAY_GROUPS[d]
            continue
        if d[:3] in DAY_NAMES:
            out.add(DAY_NAMES.index(d[:3]))
            continue
        raise ValueError('bad day "{}"'.format(d))
    return out


def fmt_days(days):
    if days == set(range(7)):
        return 'every day'
    if days == DAY_GROUPS['weekdays']:
        return 'weekdays'
    if days == DAY_GROUPS['weekends']:
        return 'weekends'
    return ','.join(DAY_NAMES[d] for d in sorted(days))


class Block:

    def __init__(self, index, task, start, end, days, mode=None, carry_over=None):
        self.index = index
        self.task = task
        self.start = start
        self.end = end
        self.days = days
        # Independent per-block mode: 'require', 'suggest', or None (fallback to schedule autonomy)
        self.mode = mode if mode in ('require', 'suggest') else None
        # Independent per-block carry-over: True, False, or None (fallback to schedule defaults)
        self.carry_over = carry_over if isinstance(carry_over, bool) else None

    def describe(self):
        return '{} {}-{} {}'.format(self.task, fmt_time(self.start), fmt_time(self.end), fmt_days(self.days))

    def block_day(self, dow, minute, abs_day):
        """If active now, return the absolute day the current block started on, else None."""
        s = self.start
        e = self.end
        if s < e:
            if s <= minute < e and dow in self.days:
                return abs_day
            return None
        if minute >= s and dow in self.days:
            return abs_day
        if (minute < e or s == e) and minute < s and (dow - 1) % 7 in self.days:
            return abs_day - 1
        return None

    def week_intervals(self):
        """Minutes of the week this block covers, as (start, end) pairs."""
        length = (self.end - self.start) % 1440 or 1440
        out = []
        for d in self.days:
            a = d * 1440 + self.start
            b = a + length
            if b <= 10080:
                out.append((a, b))
                continue
            out += [(a, 10080), (0, b - 10080)]
        return out


def blocks_overlap(a, b):
    for x0, x1 in a.week_intervals():
        for y0, y1 in b.week_intervals():
            if x0 < y1 and y0 < x1:
                return True
    return False


def parse_block(index, raw):
    if not isinstance(raw, dict):
        raise ValueError('activity must be an object')
    task = TASK_ALIASES.get(str(raw.get('task', '')).strip().lower())
    if not task:
        raise ValueError('unknown activity "{}" (use {})'.format(raw.get('task'), ', '.join(TASKS)))
    raw_mode = raw.get('mode')
    if isinstance(raw_mode, str):
        raw_mode = raw_mode.strip().lower()
    if raw_mode not in ('require', 'suggest'):
        raw_mode = None
    raw_carry = raw.get('carry_over')
    carry_over = raw_carry if isinstance(raw_carry, bool) else None
    return Block(index, task, parse_time(raw.get('start')), parse_time(raw.get('end')), parse_days(raw.get('days')),
                 mode=raw_mode, carry_over=carry_over)


class Schedule:

    def __init__(self, sid, name, enabled, members, autonomy, blocks, carry_over=True, required_carry=False):
        self.id = sid
        self.name = name
        self.enabled = enabled
        self.member_ids = {m['id'] for m in members if m.get('id') is not None}
        self.member_names = {norm_name(m.get('name', '')) for m in members if m.get('id') is None}
        self.members = members
        self.autonomy = autonomy
        self.carry_over = carry_over
        self.required_carry = required_carry
        self.blocks = blocks

    def has_member(self, sim_id, name):
        return sim_id in self.member_ids or norm_name(name) in self.member_names

    def active_block(self, dow, minute, abs_day):
        """The first block active now -> (block, block_day) or (None, None)."""
        for b in self.blocks:
            bd = b.block_day(dow, minute, abs_day)
            if bd is not None:
                return b, bd
        return None, None

    def active_blocks(self, dow, minute, abs_day):
        """Every block active now, in list order -> [(block, block_day), ...]."""
        out = []
        for b in self.blocks:
            bd = b.block_day(dow, minute, abs_day)
            if bd is not None:
                out.append((b, bd))
        return out

    def block_by_index(self, idx):
        for b in self.blocks:
            if b.index == idx:
                return b
        return None

    def block_mode(self, block):
        """Effective execution mode ('require' or 'suggest') for a specific block."""
        if getattr(block, 'mode', None) in ('require', 'suggest'):
            return block.mode
        kind = TASK_KIND.get(block.task)
        return 'suggest' if (kind is None or kind in self.autonomy) else 'require'

    def block_carry_over(self, block):
        """Whether this specific block is allowed to carry over past its time window."""
        if block is None:
            return False
        explicit = getattr(block, 'carry_over', None)
        if explicit is not None:
            return bool(explicit)
        if self.block_mode(block) == 'suggest':
            return bool(self.carry_over)
        return bool(self.required_carry)

    def autonomy_on(self, kind, dow=None, minute=None):
        """Whether autonomous behavior outside blocks is allowed for `kind` at (dow, minute).
        - If a task has mixed 'require' and 'suggest' blocks, autonomy follows the timeline:
          after a 'require' block -> autonomous OFF until the next 'suggest' block;
          once a 'suggest' block starts -> autonomous ON until the next 'require' block!"""
        if kind == 'cooking':
            return kind in self.autonomy
        task = AUTONOMY_CATEGORY.get(kind)
        if task:
            task_blocks = [b for b in self.blocks if b.task == task]
            if task_blocks:
                modes = [self.block_mode(b) for b in task_blocks]
                if all(m == 'require' for m in modes):
                    return False
                if all(m == 'suggest' for m in modes):
                    return True
                # Mixed 'require' and 'suggest' blocks:
                if dow is not None and minute is not None:
                    # 1) If currently inside an active block of this task, follow that block's mode
                    active_modes = [
                        self.block_mode(b)
                        for b in task_blocks
                        if b.block_day(dow, minute, 1) is not None
                    ]
                    if active_modes:
                        return 'require' not in active_modes
                    # 2) Otherwise follow the most recently started block of this task in the circular week
                    # Use true start times (d * 1440 + b.start) rather than split week_intervals() so
                    # Saturday overnight blocks do not inject a fake Sunday 00:00 start!
                    now_wm = (int(dow) % 7) * 1440 + int(minute)
                    best_dist = None
                    best_mode = None
                    for b in task_blocks:
                        bmode = self.block_mode(b)
                        for d in b.days:
                            s = int(d) * 1440 + int(b.start)
                            dist = (now_wm - s) % 10080
                            if best_dist is None or dist < best_dist or (dist == best_dist and bmode == 'require'):
                                best_dist = dist
                                best_mode = bmode
                    if best_mode is not None:
                        return best_mode == 'suggest'
                # No clock time provided (e.g. blocked_categories() capability check): signal limit exists
                return False
        return kind in self.autonomy

    def blocked_categories(self):
        return {AUTONOMY_CATEGORY[k] for k in AUTONOMY_KINDS if not self.autonomy_on(k)}


def parse_schedules(raw_list):
    """-> (schedules, problems). Bad activities are skipped; a Sim may belong to several schedules."""
    out = []
    problems = []
    for i, raw in enumerate(raw_list or []):
        if not isinstance(raw, dict):
            problems.append('schedule #{} is not valid'.format(i + 1))
            continue
        name = str(raw.get('name') or 'Schedule {}'.format(i + 1))
        blocks = []
        for j, rb in enumerate(raw.get('blocks') or []):
            if isinstance(rb, dict) and rb.get('enabled', True) is False:
                continue
            try:
                blocks.append(parse_block(j, rb))
            except Exception as ex:
                problems.append('{}, activity #{}: {}'.format(name, j + 1, ex))
        members = []
        seen_ids = set()
        seen_names = set()
        for m in raw.get('members') or []:
            if isinstance(m, str):
                m = {'name': m}
            if not isinstance(m, dict):
                continue
            mid = m.get('id')
            mname = norm_name(m.get('name', ''))
            if (mid is not None and mid in seen_ids) or (mid is None and mname in seen_names):
                problems.append('{} is listed twice in "{}"; using the first'.format(m.get('name', mid), name))
                continue
            if mid is not None:
                seen_ids.add(mid)
            elif mname:
                seen_names.add(mname)
            members.append(m)
        auto = raw.get('autonomy') or {}
        autonomy = {k for k in AUTONOMY_KINDS if auto.get(k, True)}
        out.append(Schedule(raw.get('id', i + 1), name, raw.get('enabled', True) is not False, members, autonomy,
                            blocks, carry_over=bool(auto.get('carry_over', True)),
                            required_carry=bool(auto.get('required_carry', False))))
    return out, problems


def find_schedule(schedules, sim_id, name):
    for s in schedules:
        if s.has_member(sim_id, name):
            return s
    return None
