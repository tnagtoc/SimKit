"""The windows in the game."""
import os

from simkit_core import game, log
from simkit_core.external_ui import notify
from simkit_cc_manager import recycle, worn
from simkit_cc_manager.library import GROUPS, GROUP_NAME, LIBRARY

TITLE = 'CC 管理'
PAGE = 200


def _text(s):
    from sims4.localization import LocalizationHelperTuning
    return LocalizationHelperTuning.get_raw_text(str(s))


def _guard(fn):
    def run(*args):
        try:
            return fn(*args)
        except Exception:
            log.error('[cc_manager] {} failed'.format(getattr(fn, '__name__', 'menu')))
            notify(TITLE, '操作没有完成，请稍后再试。')
    return run


def pick(title, text, rows, on_pick, sim_info, many=False):
    """rows: [(tag, name, description, CAS part for the picture or None, genders)]. on_pick gets the chosen tags."""
    import services
    from ui.ui_dialog_picker import ObjectPickerRow, UiObjectPicker
    client = services.client_manager().get_first_client()
    dialog = UiObjectPicker.TunableFactory().default(
        client.active_sim,
        title=lambda *a, **k: _text(title),
        text=lambda *a, **k: _text(text),
        # The game's window does not count some rows with a CAS picture, and keeps its tick greyed out below the minimum
        min_selectable=0 if many else 1,
        max_selectable=len(rows) if many else 1,
        picker_type=UiObjectPicker.UiObjectPickerObjectPickerType.OBJECT,
    )
    by_part = {}
    for n, (tag, name, desc, part, genders) in enumerate(rows, 1):
        extra = {}
        if part and part not in by_part:     # two files with the same part: only one can answer with it
            by_part[part] = tag
            gender = int(sim_info.gender)
            if genders and not genders & gender:
                gender = genders
            extra = dict(def_id=part, use_catalog_product_thumbnails=False, use_cas_catalog_product_thumbnails=True,
                         cas_catalog_gender=gender, owner_sim_id=sim_info.id, target_sim_id=sim_info.id)
        dialog.add_row(ObjectPickerRow(option_id=n, tag=tag, name=_text(name), row_description=_text(desc), **extra))

    def answered(d):
        if not d.accepted:
            return
        tags = list(d.get_result_tags())
        # Rows with a CAS picture may be answered with the part instead of the row, as in the game's own tattoo window
        parts = list(d.get_result_definitions_and_counts()[0] or ())
        for part in parts:
            tag = by_part.get(part)
            if tag is not None and tag not in tags:
                tags.append(tag)
        if many:
            log.info('[cc_manager] picked rows {}, parts {} -> {} file(s)'.format(
                list(d.picked_results)[:20], parts[:20], len(tags)))
        if tags:
            on_pick(tags if many else tags[0])

    dialog.add_listener(_guard(answered))
    dialog.show_dialog()


@_guard
def open_menu(sim_info):
    if not LIBRARY.ready:
        LIBRARY.start()
        notify(TITLE, '正在读取 CC（{}/{}），请稍后再打开。'.format(LIBRARY.done, LIBRARY.total or '…'))
        return
    waiting, binned = recycle.waiting(), recycle.binned()
    rows = [
        ('worn', '{} 身上的 CC'.format(game.sim_name(sim_info)), '所有套装、五官和皮肤', None, 0),
        ('all', '全部 CC', '{} 个文件'.format(len(LIBRARY.files)), None, 0),
        ('waiting', '待清理', '{} 个文件'.format(len(waiting)), None, 0),
        ('bin', '回收站', '{} 个文件'.format(len(binned)), None, 0),
    ]
    screens = {'worn': show_worn, 'all': show_groups, 'waiting': show_waiting, 'bin': show_bin}
    pick(TITLE, '', rows, lambda tag: screens[tag](sim_info), sim_info)


def describe(entry):
    parts = ['、'.join(GROUP_NAME[g] for g in entry['groups'])]
    if entry['items'] > 1:
        parts.append('这个文件里有 {} 件'.format(entry['items']))
    if entry['colours'] > entry['items']:
        parts.append('{} 个颜色'.format(entry['colours']))
    return ' · '.join(parts)


def _name(rel):
    return os.path.splitext(os.path.basename(rel))[0]


def _choose_files(title, files, sim_info):
    """files: [(path inside Mods, part for the picture)]"""
    taken = {i['file'] for i in recycle.waiting()}
    root = recycle.mods_root()
    rows = []
    for rel, part in files:
        entry = LIBRARY.files[rel]
        if rel not in taken and os.path.exists(os.path.join(root, rel)):
            rows.append((rel, _name(rel), describe(entry), part, entry['genders']))
    if not rows:
        notify(TITLE, '没有找到 CC。')
        return

    def chosen(tags):
        n = recycle.add([(rel, describe(LIBRARY.files[rel])) for rel in tags])
        notify(TITLE, '已加入待清理：{} 个文件。关闭游戏后移到回收站，30 天后删除。'.format(n))

    _pages(title, '选择要清理的 CC', rows, chosen, sim_info)


def _pages(title, text, rows, on_pick, sim_info):
    if len(rows) <= PAGE:
        pick(title, text, rows, on_pick, sim_info, many=True)
        return
    parts = [rows[i:i + PAGE] for i in range(0, len(rows), PAGE)]
    menu = [(n, '第 {} 页'.format(n + 1), '{} … {}'.format(p[0][1], p[-1][1]), None, 0) for n, p in enumerate(parts)]
    pick(title, '', menu, lambda n: pick(title, text, parts[n], on_pick, sim_info, many=True), sim_info)


def show_worn(sim_info):
    files = []
    for rel, i in worn.files_on(sim_info, LIBRARY):
        # Skin tones and presets have no picture
        files.append((rel, i if LIBRARY.files[rel]['thumb'] else None))
    _choose_files('{} 身上的 CC'.format(game.sim_name(sim_info)), files, sim_info)


def show_groups(sim_info):
    counts = {}
    for e in LIBRARY.files.values():
        for g in e['groups']:
            counts[g] = counts.get(g, 0) + 1
    rows = [(g, name, '{} 个文件'.format(counts[g]), None, 0) for g, name in GROUPS if g in counts]
    if not rows:
        notify(TITLE, '没有找到 CC。')
        return

    def chosen(group):
        files = sorted((rel for rel, e in LIBRARY.files.items() if group in e['groups']), key=lambda r: _name(r).lower())
        _choose_files(GROUP_NAME[group], [(rel, LIBRARY.files[rel]['thumb']) for rel in files], sim_info)

    pick('全部 CC', '', rows, chosen, sim_info)


def show_waiting(sim_info):
    items = recycle.waiting()
    if not items:
        notify(TITLE, '待清理里没有文件。')
        return
    rows = [(i['id'], _name(i['file']), i['text'], None, 0) for i in items]
    _pages('待清理', '选择不清理的 CC', rows,
           lambda ids: notify(TITLE, '已取消清理：{} 个文件。'.format(recycle.cancel(ids))), sim_info)


def show_bin(sim_info):
    items = recycle.binned()
    if not items:
        notify(TITLE, '回收站里没有文件。')
        return
    rows = [(i['id'], _name(i['file']), '{} · {} 天后删除'.format(i['text'], recycle.days_left(i)), None, 0)
            for i in items]
    _pages('回收站', '选择要恢复的 CC', rows,
           lambda ids: notify(TITLE, '已恢复：{} 个文件。重启游戏后生效。'.format(recycle.restore(ids))), sim_info)
