"""The to-clean list and the recycle bin.

The game keeps its .package files open, so chosen files are moved after it closes: they are added to the panel's own
list of things to do at that moment (_pending_updates/pending.json) as a copy into the bin and a delete.
The bin is the folder SimKit_RecycleBin next to Mods, where the game does not look for CC."""
import json
import os
import stat
import time

from simkit_core import log, paths
from simkit_cc_manager import package
from simkit_cc_manager.library import mods_root

KEEP_SECONDS = 30 * 24 * 3600
OWNER = 'cc_manager'


def list_path():
    return os.path.join(paths.mod_dir(), 'SimKit_cc_manager.json')


def bin_dir():
    return os.path.join(os.path.dirname(mods_root()), 'SimKit_RecycleBin')


def pending_path():
    return os.path.join(paths.mod_dir(), '_pending_updates', 'pending.json')


def _save(path, data):
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _load():
    """An unreadable list raises: writing over it would lose track of the files in the bin."""
    if not os.path.exists(list_path()):
        return []
    with open(list_path(), 'r', encoding='utf-8') as f:
        return json.load(f)['items']


def _save_items(items):
    """The panel's recycle bin list reads the second half of each entry. It only moves or deletes the file itself:
    an entry whose file is gone from the bin is dropped here the next time."""
    _drop_previews(items)
    for item in items:
        item.update(title=os.path.splitext(os.path.basename(item['file']))[0], path=_binned(item), restore_to=_source(item))
        for key, kind in (('image', 'image'), ('image_mask', 'mask')):
            item.pop(key, None)
            if os.path.exists(_preview(item, kind)):
                item[key] = _preview(item, kind)
    _save(list_path(), {'items': items})


def _source(item):
    return os.path.join(mods_root(), item['file'])


def _binned(item):
    return os.path.join(bin_dir(), item['bin'])


def _pending_actions():
    """The panel may be replacing this file at the same moment: try again before giving up."""
    for attempt in range(4):
        try:
            if not os.path.exists(pending_path()):
                return []
            with open(pending_path(), 'r', encoding='utf-8-sig') as f:
                return json.load(f).get('actions') or []
        except (OSError, ValueError):
            if attempt == 3:
                raise
            time.sleep(0.03)


def preview_dir():
    return os.path.join(paths.mod_dir(), 'SimKit_cc_manager_previews')


def _preview(item, kind='image'):
    return os.path.join(preview_dir(), item['id'] + ('.img' if kind == 'image' else '.mask'))


def _make_previews(items):
    """Pictures for the panel's list: the one in the CC file itself, else the one the game made and keeps."""
    missing = {}
    try:
        for item in items:
            if os.path.exists(_preview(item)):
                continue
            try:
                pictures, parts = package.read_pictures(_binned(item) if os.path.exists(_binned(item)) else _source(item))
            except (OSError, package.BadPackage):
                continue
            if pictures:
                _save_preview(item, next(iter(pictures.values())))
            elif parts:
                missing[item['id']] = (item, parts)
        made = os.path.join(os.path.dirname(mods_root()), 'localthumbcache.package')
        if missing and os.path.exists(made):
            pictures, _ = package.read_pictures(made, {p for _i, parts in missing.values() for p in parts})
            for item, parts in missing.values():
                picture = next((pictures[p] for p in parts if p in pictures), None)
                if picture:
                    _save_preview(item, picture)
    except Exception:
        log.error('[cc_manager] could not make the previews')


def _save_preview(item, picture):
    os.makedirs(preview_dir(), exist_ok=True)
    for kind, data in (('mask', picture[1]), ('image', picture[0])):
        if data:
            with open(_preview(item, kind), 'wb') as f:
                f.write(data)


def _drop_previews(items):
    """Pictures of files that are neither on the list nor in the bin."""
    keep = {i['id'] for i in items}
    try:
        for name in os.listdir(preview_dir()) if os.path.isdir(preview_dir()) else ():
            if os.path.splitext(name)[0] not in keep:
                os.remove(os.path.join(preview_dir(), name))
    except OSError:
        pass


def _write_pending(items):
    """Make the panel's list hold exactly these files of ours; its own entries stay as they are."""
    old = _pending_actions()
    actions = [a for a in old if a.get('owner') != OWNER]
    for item in items:
        src, dst = _source(item), _binned(item)
        # The panel lists the entries that have a title, and takes one off by removing all with the same item
        actions.append({'kind': 'copy', 'staged': src, 'target': dst, 'owner': OWNER, 'item': item['id']})
        shown = {'kind': 'delete', 'target': src, 'owner': OWNER, 'item': item['id'],
                 'title': os.path.splitext(os.path.basename(item['file']))[0], 'desc': item['text']}
        shown.update({k: item[k] for k in ('image', 'image_mask') if k in item})
        actions.append(shown)
    if actions == old:
        return
    folder = os.path.dirname(pending_path())
    if actions:
        os.makedirs(folder, exist_ok=True)
        _save(pending_path(), {'actions': actions})
    elif os.path.exists(pending_path()):
        os.remove(pending_path())
        try:
            os.rmdir(folder)
        except OSError:
            pass


def _state(item, queued):
    """'waiting' for the game to close, 'bin', or None: taken off the list, also when that was done in the panel."""
    in_mods, in_bin = os.path.exists(_source(item)), os.path.exists(_binned(item))
    if in_bin and (item['id'] not in queued or not in_mods):
        return 'bin'
    return 'waiting' if in_mods and item['id'] in queued else None


def _read():
    items = _load()
    queued = {a.get('item') or a.get('cc') for a in _pending_actions() if a.get('owner') == OWNER}
    return [(i, s) for i, s in ((i, _state(i, queued)) for i in items) if s]


def waiting():
    return [i for i, s in _read() if s == 'waiting']


def binned():
    return [i for i, s in _read() if s == 'bin']


def days_left(item, now=None):
    return max(0, -int(-(_deleted_at(item) + KEEP_SECONDS - (now or time.time())) // 86400))


def _deleted_at(item):
    try:
        # On Windows this is when the copy in the bin was made
        return max(item['time'], os.path.getctime(_binned(item)))
    except OSError:
        return item['time']


def refresh(now=None):
    """On entering the game: empty what has been in the bin for 30 days, and see that the rest is still planned."""
    now = now or time.time()
    keep, wait = [], []
    for item, state in _read():
        if state == 'bin' and now - _deleted_at(item) >= KEEP_SECONDS:
            try:
                os.remove(_binned(item))
                log.info('[cc_manager] 30 days in the recycle bin, deleted: {}'.format(item['file']))
                continue
            except OSError:
                log.error('[cc_manager] could not delete {}'.format(item['bin']))
        keep.append(item)
        if state == 'waiting':
            wait.append(item)
    if keep or os.path.exists(list_path()):
        _make_previews(keep)
        _save_items(keep)
    _set_waiting(wait)


def _set_waiting(items):
    if items:
        os.makedirs(bin_dir(), exist_ok=True)
    _write_pending(items)
    if items:
        start_watcher()


def add(files):
    """files: [(path inside Mods, description)]. Returns how many were added."""
    current = _read()
    taken = {i['file'] for i, s in current if s == 'waiting'}
    names = {i['id'] for i, _ in current}
    now = time.time()
    stamp = time.strftime('%Y%m%d%H%M%S', time.localtime(now))
    new = []
    for rel, text in files:
        if rel in taken or not os.path.exists(os.path.join(mods_root(), rel)):
            continue
        n = 1
        while '{}_{}'.format(stamp, n) in names:
            n += 1
        uid = '{}_{}'.format(stamp, n)
        names.add(uid)
        stem = os.path.splitext(os.path.basename(rel))[0]
        item = {'id': uid, 'file': rel, 'bin': '{}_{}.package'.format(uid, stem[:40].rstrip(' .')), 'text': text, 'time': now}
        try:
            # A read-only file can be copied but not deleted
            os.chmod(_source(item), stat.S_IREAD | stat.S_IWRITE)
        except OSError:
            pass
        new.append(item)
    if new:
        _make_previews(new)
        _save_items([i for i, _ in current] + new)
        _set_waiting([i for i, s in current if s == 'waiting'] + new)
    return len(new)


def cancel(ids):
    """Take files off the to-clean list."""
    ids = set(ids)
    current = _read()
    gone = [i for i, s in current if s == 'waiting' and i['id'] in ids]
    _write_pending([i for i, s in current if s == 'waiting' and i['id'] not in ids])
    _save_items([i for i, _ in current if i not in gone])
    return len(gone)


def restore(ids):
    """Put files from the bin back where they were. Returns how many were put back."""
    ids = set(ids)
    current = _read()
    _write_pending([i for i, s in current if s == 'waiting'])
    back = []
    for item, state in current:
        if state != 'bin' or item['id'] not in ids:
            continue
        target = _source(item)
        base, ext = os.path.splitext(target)
        n = 2
        while os.path.exists(target):
            target = '{} ({}){}'.format(base, n, ext)
            n += 1
        try:
            os.makedirs(os.path.dirname(target), exist_ok=True)
            os.rename(_binned(item), target)
            back.append(item)
        except OSError:
            log.error('[cc_manager] could not put back {}'.format(item['file']))
    _save_items([i for i, _ in current if i not in back])
    return len(back)


def start_watcher():
    """The panel's hidden helper: waits for the game to close, then does what is in pending.json. A second one quits."""
    try:
        import ctypes
        folder = paths.mod_dir()
        rc = ctypes.windll.shell32.ShellExecuteW(
            None, 'open', paths.panel_exe_path(), '--wait-apply "{}"'.format(folder), folder, 0)
        if int(rc) <= 32:
            log.info('[cc_manager] could not start the panel helper ({})'.format(int(rc)))
    except Exception:
        log.error('[cc_manager] could not start the panel helper')
