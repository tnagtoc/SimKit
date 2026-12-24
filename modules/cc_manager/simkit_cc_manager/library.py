"""The list of CAS files in the Mods folder. Built a little at a time so the game never stops for it, and kept on
disk: later sessions only read files that are new or changed."""
import json
import os
import time

from simkit_core import log, paths
from simkit_cc_manager import package

STEP_SECONDS = 0.006
CACHE_VERSION = 1

GROUPS = [
    ('hair', '头发'), ('clothes', '衣服'), ('shoes', '鞋子'), ('accessory', '帽子和配饰'), ('makeup', '妆容'),
    ('face', '五官'), ('skin', '皮肤和皮肤细节'), ('tattoo', '纹身'), ('nails', '美甲'),
    ('preset', '预设和滑块'), ('other', '其他'),
]
GROUP_NAME = dict(GROUPS)

_BODY = {}
for _group, _types in (
    ('hair', (2, 75)),
    ('clothes', (5, 6, 7, 9, 36, 42)),
    ('shoes', (8,)),
    ('accessory', (1, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 88, 115)),
    ('makeup', (29, 30, 31, 32, 33)),
    ('face', (3, 4, 28, 34, 35, 37, 60, 63, 64, 65, 66, 67, 68, 69)),
    ('skin', (38, 39, 40, 41, 43, 44, 55, 56, 57, 58, 62, 70, 71, 72, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87,
              89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 112, 116)),
    ('tattoo', (45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 113)),
    ('nails', (73, 74)),
):
    for _t in _types:
        _BODY[_t] = _group


def mods_root():
    """The game's Mods folder that SimKit is in, or None."""
    p = paths.mod_dir()
    nearest = None
    while True:
        parent, name = os.path.split(p)
        if name.lower() == 'mods':
            nearest = nearest or p
            if any(os.path.exists(os.path.join(parent, x)) for x in ('Options.ini', 'GameVersion.txt', 'saves')):
                return p
        if parent == p:
            return nearest
        p = parent


def cache_path():
    return os.path.join(paths.mod_dir(), 'SimKit_cc_manager_cache.json')


def _belongs_to_script(stem, scripts):
    """WickedWhims.package next to WickedWhims.ts4script is part of that mod."""
    a = stem.lower()
    for s in scripts:
        n = len(os.path.commonprefix([a, s]))
        if n >= 6 and n >= 0.6 * min(len(a), len(s)):
            return True
    return False


class Library:

    def __init__(self):
        self.files = {}       # path inside Mods -> entry
        self.by_id = {}       # part / skin tone / preset id -> [path inside Mods]
        self.ready = False
        self.done = self.total = 0
        self._job = None

    def start(self):
        if self._job is None and not self.ready:
            self._job = self._run()

    def step(self):
        if self._job is None:
            return
        end = time.perf_counter() + STEP_SECONDS
        try:
            while time.perf_counter() < end:
                next(self._job)
        except StopIteration:
            self._job = None
            self.ready = True
        except Exception:
            self._job = None
            log.error('[cc_manager] could not list the CC files')

    def _run(self):
        self.done = self.total = 0
        root = mods_root()
        if root is None:
            log.info('[cc_manager] Mods folder not found above {}'.format(paths.mod_dir()))
            return
        cache = {}
        try:
            with open(cache_path(), 'r', encoding='utf-8') as f:
                data = json.load(f)
            if data.get('version') == CACHE_VERSION:
                cache = data['files']
        except (OSError, ValueError, KeyError, AttributeError):
            pass
        yield
        own = os.path.normcase(paths.mod_dir())
        found = []
        for folder, dirs, names in os.walk(root):
            if os.path.normcase(folder) == own:
                dirs[:] = []
                continue
            scripts = [n[:-10].lower() for n in names if n.lower().endswith('.ts4script')]
            for n in names:
                if n.lower().endswith('.package') and not _belongs_to_script(n[:-8], scripts):
                    found.append(os.path.join(folder, n))
            yield
        self.total = len(found)
        files = {}
        changed = False
        for full in found:
            self.done += 1
            rel = os.path.relpath(full, root)
            try:
                st = os.stat(full)
                old = cache.get(rel)
                if old and old['size'] == st.st_size and old['time'] == int(st.st_mtime):
                    entry = old
                else:
                    changed = True
                    entry = yield from self._read(full)
                    entry['size'] = st.st_size
                    entry['time'] = int(st.st_mtime)
                files[rel] = entry
            except Exception:
                log.info('[cc_manager] skipped a file that could not be read: {}'.format(rel))
            yield
        by_id = {}
        for rel, entry in files.items():
            for i in entry.get('ids', ()):
                by_id.setdefault(i, []).append(rel)
            yield
        self.files = {rel: e for rel, e in files.items() if e['groups']}
        self.by_id = by_id
        log.info('[cc_manager] {} CAS files among {} packages'.format(len(self.files), len(found)))
        if changed or len(files) != len(cache):
            try:
                tmp = cache_path() + '.tmp'
                with open(tmp, 'w', encoding='utf-8') as f:
                    json.dump({'version': CACHE_VERSION, 'files': files}, f, ensure_ascii=False, separators=(',', ':'))
                os.replace(tmp, cache_path())
            except OSError:
                log.error('[cc_manager] could not save the CC list')

    def _read(self, full):
        """What one file holds. 'groups' is empty for files that are not CAS content."""
        nothing = {'groups': []}
        with open(full, 'rb') as f:
            try:
                index = package.read_index(f)
            except package.BadPackage:
                return nothing
            types = {e[0] for e in index}
            if types & package.NOT_CAS:
                return nothing
            groups, items, ids = set(), set(), []
            colours = genders = 0
            thumb = None
            for n, (kind, inst, offset, size, comp) in enumerate(index):
                if kind == package.CASP:
                    part = package.read_casp(f, offset, size, comp)
                    if part is None or not 0 < part[0] < 1000:
                        part = (_body_type_from_game(inst), inst, 0x3000)
                    groups.add(_BODY.get(part[0], 'other'))
                    items.add((part[0], part[1]))
                    colours += 1
                    genders |= part[2] & 0x3000
                    if thumb is None:
                        thumb = inst
                    ids.append(inst)
                    yield
                elif kind == package.SKINTONE:
                    groups.add('skin')
                    items.add(inst)
                    colours += 1
                    ids.append(inst)
                elif kind in (package.SCULPT, package.SIM_MODIFIER, package.CAS_PRESET):
                    ids.append(inst)
                if not n % 500:
                    yield
            if not groups:
                if types & {package.SCULPT, package.SIM_MODIFIER, package.CAS_PRESET}:
                    groups.add('preset')
                elif types & package.CAS_ONLY:
                    groups.add('other')
                else:
                    return nothing
        return {'groups': [g for g, _ in GROUPS if g in groups], 'items': len(items), 'colours': colours,
                'ids': sorted(set(ids)), 'thumb': thumb, 'genders': genders}


def _body_type_from_game(part_id):
    try:
        from cas.cas import get_caspart_bodytype
        return int(get_caspart_bodytype(part_id) or 0)
    except Exception:
        return 0


LIBRARY = Library()
