"""SimKit release builder (runs on GitHub Actions, Windows + Python 3.7 - see .github/workflows/release.yml):
1) Compiles lightweight C# WPF SimKit_Panel.exe (.NET 4.8, ~160KB, all icons embedded)
2) Runs automated Python 3.7 tests
3) Compiles SimKit_Core.ts4script + every module in modules/<name>/ (skipping _template)
4) Generates dist/release_repo/ (uploaded to GitHub Releases v{SUITE_VERSION}) + catalog.json with SHA-256
5) Copies catalog.json to repo root too (for raw/jsDelivr fallback)
6) Creates dist/SimKit_Release.zip (starter pack users unzip straight into Mods\\)
"""
import glob
import hashlib
import json
import os
import py_compile
import re
import shutil
import subprocess
import sys
import zipfile

SUITE_VERSION = '1.4.15'
PANEL_CHANGELOG = (
    'v1.4.8：连不上 GitHub 时，模组会自动换用备用下载源。\n'
    'v1.4.7：模块设置页可以显示模块的回收站，撤销移除或彻底删除。\n'
    'v1.4.6：准备移除的清单可以显示预览图。\n'
    'v1.4.5：更新提醒和自动更新改为跟随当前安装的版本：正式版只更新正式版，测试版只更新测试版。\n'
    'v1.4.4：模块中心的正式版和测试版改为并排显示；已安装的版本旁显示正式版或测试版标签。\n'
    'v1.4.3：模块中心分开显示最新正式版和最新测试版，可以分别更新；自动更新只更新正式版。\n'
    'v1.4.2：模块设置页可以显示准备移除的文件并逐条取消，也可以在游戏中打开模块的窗口。\n'
    'v1.4.1：模块中心按下载次数排序；模块不再共用图标。\n'
    'v1.4.0：日程活动列表改由日程表模组提供，以后新增活动不用更新面板；修复自动更新。\n'
    'v1.3.1：模块设置页新增通用的「列表」控件（可逐条添加/删除、每条显示模块提供的进度条和数值）；模块图标改由模块自带，以后新模块或换图标都不用更新面板；忠诚伴侣（原挚爱）的设置页改由模块自己定义。'
)
STARTER_MODULE_IDS = {'schedules'}
CORE_CHANGELOG = 'v1.0.3：无功能变化，随套件版本号更新。'
REPO_RELEASE_BASE = 'https://github.com/tnagtoc/SimKit/releases/download/v{}/'.format(SUITE_VERSION)

PROJ = os.path.dirname(os.path.abspath(__file__))
CORE_SRC = os.path.join(PROJ, 'core')
MODULES_DIR = os.path.join(PROJ, 'modules')
WPF_SRC = os.path.join(PROJ, 'wpf_app')
ICONS_DIR = os.path.join(PROJ, 'assets', 'icons')
DIST_DIR = os.path.join(PROJ, 'dist')
REPO_DIST = os.path.join(DIST_DIR, 'release_repo')
BUILD_DIR = os.path.join(PROJ, '_build_tmp')

NET48_DIR = r'C:\Windows\Microsoft.NET\Framework64\v4.0.30319'
CSC_EXE = os.path.join(NET48_DIR, 'csc.exe')
WPF_DIR = os.path.join(NET48_DIR, 'WPF')


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            h.update(chunk)
    return h.hexdigest()


def build_ico():
    from PIL import Image
    src = os.path.join(ICONS_DIR, 'simkit_app.png')
    if not os.path.isfile(src):
        src = os.path.join(ICONS_DIR, 'menu.png')
    ico = os.path.join(ICONS_DIR, 'app.ico')
    im = Image.open(src).convert('RGBA')
    im.save(ico, format='ICO', sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return ico


def build_wpf_exe():
    os.makedirs(DIST_DIR, exist_ok=True)
    os.makedirs(REPO_DIST, exist_ok=True)
    ico = build_ico()
    out_exe = os.path.join(REPO_DIST, 'SimKit_Panel.exe')
    cs_files = sorted(glob.glob(os.path.join(WPF_SRC, '*.cs')))
    refs = [
        os.path.join(WPF_DIR, 'PresentationFramework.dll'),
        os.path.join(WPF_DIR, 'PresentationCore.dll'),
        os.path.join(WPF_DIR, 'WindowsBase.dll'),
        os.path.join(NET48_DIR, 'System.Xaml.dll'),
        os.path.join(NET48_DIR, 'System.Web.Extensions.dll'),
        os.path.join(NET48_DIR, 'System.IO.Compression.dll'),
        os.path.join(NET48_DIR, 'System.IO.Compression.FileSystem.dll'),
    ]
    cmd = [
        CSC_EXE, '/nologo', '/target:winexe', '/optimize+', '/platform:anycpu', '/utf8output',
        '/win32icon:' + ico, '/out:' + out_exe,
    ]
    for r in refs:
        cmd.append('/reference:' + r)
    for png in sorted(glob.glob(os.path.join(ICONS_DIR, '*.png'))):
        cmd.append('/resource:{},icon.{}'.format(png, os.path.basename(png)))
    cmd.extend(cs_files)

    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stdout)
        print(res.stderr)
        raise RuntimeError('csc.exe failed')
    print('  built SimKit_Panel.exe: {:,} bytes ({:.1f} KB)'.format(
        os.path.getsize(out_exe), os.path.getsize(out_exe) / 1024.0))
    return out_exe


def _compile_tree_to_ts4script(src_dir, out_ts4, bundle_ctypes=False):
    if os.path.isdir(BUILD_DIR):
        shutil.rmtree(BUILD_DIR)
    os.makedirs(BUILD_DIR, exist_ok=True)

    old_cwd = os.getcwd()
    os.chdir(src_dir)
    try:
        for root, _dirs, files in os.walk('.'):
            for fn in sorted(files):
                if not fn.endswith('.py'):
                    continue
                rel = os.path.relpath(os.path.join(root, fn), '.')
                out_pyc = os.path.join(BUILD_DIR, rel[:-3] + '.pyc')
                os.makedirs(os.path.dirname(out_pyc), exist_ok=True)
                py_compile.compile(rel, cfile=out_pyc, doraise=True)
    finally:
        os.chdir(old_cwd)

    if bundle_ctypes:
        # The game's Python has no ctypes; bundle the standard library one, compiled by this Python 3.7.
        ctypes_src = os.path.join(sys.prefix, 'Lib', 'ctypes')
        if not os.path.isfile(os.path.join(ctypes_src, '__init__.py')):
            raise RuntimeError('ctypes not found at ' + ctypes_src)
        for root, dirs, files in os.walk(ctypes_src):
            dirs[:] = [d for d in dirs if d not in ('test', 'macholib', '__pycache__')]
            for fn in sorted(files):
                if not fn.endswith('.py'):
                    continue
                rel = os.path.relpath(os.path.join(root, fn), ctypes_src)
                dest = os.path.join(BUILD_DIR, 'ctypes', rel[:-3] + '.pyc')
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                py_compile.compile(os.path.join(root, fn), cfile=dest, doraise=True)

    with zipfile.ZipFile(out_ts4, 'w', zipfile.ZIP_DEFLATED) as zf:
        for root, _dirs, files in os.walk(BUILD_DIR):
            for fn in sorted(files):
                full = os.path.join(root, fn)
                arc = os.path.relpath(full, BUILD_DIR).replace(os.sep, '/')
                zf.write(full, arc)

    shutil.rmtree(BUILD_DIR, ignore_errors=True)
    print('  built {}: {:,} bytes'.format(os.path.basename(out_ts4), os.path.getsize(out_ts4)))


def compile_py37_step():
    os.makedirs(REPO_DIST, exist_ok=True)
    # 1. Core
    _compile_tree_to_ts4script(CORE_SRC, os.path.join(REPO_DIST, 'SimKit_Core.ts4script'), bundle_ctypes=True)
    # 2. All modules (skip folders starting with '_')
    for mod_name in sorted(os.listdir(MODULES_DIR)):
        if mod_name.startswith('_'):
            continue
        mod_path = os.path.join(MODULES_DIR, mod_name)
        meta_path = os.path.join(mod_path, 'module.json')
        if not os.path.isfile(meta_path):
            continue
        meta = json.load(open(meta_path, encoding='utf-8'))
        script_name = meta.get('script_file') or 'SimKit_{}.ts4script'.format(meta['id'])
        out_ts4 = os.path.join(REPO_DIST, script_name)
        _compile_tree_to_ts4script(mod_path, out_ts4, bundle_ctypes=False)


def _is_newer(a, b):
    return [int(x) for x in a.split('.')] > [int(x) for x in b.split('.')]


def merge_channels(entry, old):
    """The catalog entry of a module: its latest 正式版, with its latest 测试版 under "test_version" (or just the 测试版
    if there never was a 正式版). What is built now is one of them; the other is kept from the catalog of the last
    release, whose files stay online. Panels before 1.4.3 only see the 正式版 this way."""
    old = dict(old or {})
    old_test = old.pop('test_version', None) or (old if old.get('channel') == '测试版' else None)
    old_release = old if old.get('channel') == '正式版' else None
    if entry['channel'] == '正式版':
        release, test = entry, old_test
    else:
        release, test = old_release, entry
    if release is None:
        return dict(test)
    res = dict(release)
    if test is not None and _is_newer(test['version'], release['version']):
        res['test_version'] = test
    return res


def build_catalog():
    with open(os.path.join(PROJ, 'catalog.json'), encoding='utf-8') as f:
        last_released = {m['id']: m for m in json.load(f)['modules']}
    core_pkg_src = os.path.join(PROJ, 'package_src', 'SimKit_Core.package')
    core_pkg_dst = os.path.join(REPO_DIST, 'SimKit_Core.package')
    shutil.copy2(core_pkg_src, core_pkg_dst)

    core_ts4 = os.path.join(REPO_DIST, 'SimKit_Core.ts4script')
    panel_exe = os.path.join(REPO_DIST, 'SimKit_Panel.exe')

    # Package each module into module_<id>.zip for in-panel Store install/update
    catalog_modules = []
    installed_modules = {}
    built_module_files = []

    starter_pictures = []
    for mod_name in sorted(os.listdir(MODULES_DIR)):
        if mod_name.startswith('_'):
            continue
        mod_path = os.path.join(MODULES_DIR, mod_name)
        meta_path = os.path.join(mod_path, 'module.json')
        if not os.path.isfile(meta_path):
            continue
        meta = json.load(open(meta_path, encoding='utf-8'))
        mid = meta['id']
        # The panel only updates 正式版 by itself
        if meta.get('channel') not in ('正式版', '测试版'):
            raise SystemExit('{}: "channel" must be 正式版 or 测试版'.format(meta_path))
        script_name = meta.get('script_file') or 'SimKit_{}.ts4script'.format(mid)
        script_path = os.path.join(REPO_DIST, script_name)
        mod_zip_name = 'module_{}.zip'.format(mid)
        mod_zip_path = os.path.join(REPO_DIST, mod_zip_name)

        files_in_mod = [script_name]
        with zipfile.ZipFile(mod_zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.write(meta_path, 'module.json')
            zf.write(script_path, script_name)
            for pkg in sorted(glob.glob(os.path.join(mod_path, '*.package'))):
                zf.write(pkg, os.path.basename(pkg))
                files_in_mod.append(os.path.basename(pkg))
            # The module's own icon travels with the module (the panel saves it into Mods/SimKit_icons)
            icon_name = meta.get('icon') or ''
            icon_src = os.path.join(mod_path, icon_name) if icon_name else ''
            has_icon = bool(icon_name) and os.path.isfile(icon_src)
            # so do its other pictures (activity icons)
            pictures = [os.path.basename(x) for x in sorted(glob.glob(os.path.join(mod_path, '*.png')))]
            for pic in pictures:
                zf.write(os.path.join(mod_path, pic), pic)

        entry = dict(meta)
        entry['files'] = files_in_mod
        entry['zip_url'] = REPO_RELEASE_BASE + mod_zip_name
        entry['sha256'] = sha256_file(mod_zip_path)
        entry['size'] = os.path.getsize(mod_zip_path)
        if has_icon:
            icon_asset = 'icon_{}.png'.format(mid)
            shutil.copy2(icon_src, os.path.join(REPO_DIST, icon_asset))
            entry['icon_url'] = REPO_RELEASE_BASE + icon_asset
            entry['icon_sha256'] = sha256_file(icon_src)
        for pic in pictures:
            if pic == icon_name:
                continue
            asset = 'icon_{}_{}'.format(mid, pic)
            shutil.copy2(os.path.join(mod_path, pic), os.path.join(REPO_DIST, asset))
            entry.setdefault('extra_icons', []).append({
                'icon': pic, 'icon_url': REPO_RELEASE_BASE + asset,
                'icon_sha256': sha256_file(os.path.join(mod_path, pic)),
            })
            if mid in STARTER_MODULE_IDS:
                starter_pictures.append((os.path.join(mod_path, pic), 'SimKit_icons/' + pic))
        catalog_modules.append(merge_channels(entry, last_released.get(mid)))

        inst_entry = dict(meta)
        inst_entry['files'] = files_in_mod
        installed_modules[mid] = inst_entry
        built_module_files.append((mid, script_path, script_name))

    catalog = {
        'suite_version': SUITE_VERSION,
        'repo': 'https://github.com/tnagtoc/SimKit',
        'panel': {
            'version': PANEL_VERSION,
            'url': REPO_RELEASE_BASE + 'SimKit_Panel.exe',
            'sha256': sha256_file(panel_exe),
            'size': os.path.getsize(panel_exe),
            'changelog': PANEL_CHANGELOG,
        },
        'core': {
            'version': CORE_VERSION,
            'changelog': CORE_CHANGELOG,
            'files': [
                {
                    'name': 'SimKit_Core.ts4script',
                    'url': REPO_RELEASE_BASE + 'SimKit_Core.ts4script',
                    'sha256': sha256_file(core_ts4),
                },
                {
                    'name': 'SimKit_Core.package',
                    'url': REPO_RELEASE_BASE + 'SimKit_Core.package',
                    'sha256': sha256_file(core_pkg_dst),
                },
            ],
        },
        'modules': catalog_modules,
    }

    # Write catalog.json both into dist/release_repo/ AND repo root (for raw/jsDelivr fallback)
    for cat_path in (os.path.join(REPO_DIST, 'catalog.json'), os.path.join(PROJ, 'catalog.json')):
        with open(cat_path, 'w', encoding='utf-8') as f:
            json.dump(catalog, f, indent=2, ensure_ascii=False)
    print('  generated catalog.json with SHA-256 hashes')

    # Basic release edition: only Core + Panel + Schedules preinstalled; other modules (e.g. baby_care)
    # stay in the online Module Center for users to install on demand.
    release_installed_modules = {
        mid: entry for mid, entry in installed_modules.items() if mid in STARTER_MODULE_IDS
    }
    release_installed_manifest = {
        'core_version': CORE_VERSION,
        'panel_version': PANEL_VERSION,
        'modules': release_installed_modules,
    }
    release_inst_tmp = os.path.join(DIST_DIR, 'SimKit_installed_release.json')
    with open(release_inst_tmp, 'w', encoding='utf-8') as f:
        json.dump(release_installed_manifest, f, indent=2, ensure_ascii=False)

    # Starter pack zip (Basic Edition: users unzip straight into Mods\)
    release_zip = os.path.join(DIST_DIR, 'SimKit_Release.zip')
    release_files = [
        (core_ts4, 'SimKit_Core.ts4script'),
        (core_pkg_dst, 'SimKit_Core.package'),
        (panel_exe, 'SimKit_Panel.exe'),
        (release_inst_tmp, 'SimKit_installed.json'),
        (os.path.join(PROJ, 'README.md'), 'README.txt'),
    ] + [(src, name) for mid, src, name in built_module_files if mid in STARTER_MODULE_IDS] + starter_pictures

    with zipfile.ZipFile(release_zip, 'w', zipfile.ZIP_DEFLATED) as zf:
        for src, dst_name in release_files:
            zf.write(src, 'SimKit/' + dst_name)
    shutil.copy2(release_zip, os.path.join(REPO_DIST, 'SimKit_Release.zip'))
    print('  built SimKit_Release.zip (Basic Edition): {:,} bytes ({:.1f} KB)'.format(
        os.path.getsize(release_zip), os.path.getsize(release_zip) / 1024.0))

    # Clean edition: Core + Panel only, no modules preinstalled (install them from the panel's Module Center).
    clean_inst_tmp = os.path.join(DIST_DIR, 'SimKit_installed_clean.json')
    with open(clean_inst_tmp, 'w', encoding='utf-8') as f:
        json.dump({'core_version': CORE_VERSION, 'panel_version': PANEL_VERSION, 'modules': {}},
                  f, indent=2, ensure_ascii=False)
    clean_zip = os.path.join(REPO_DIST, 'SimKit_Clean.zip')
    with zipfile.ZipFile(clean_zip, 'w', zipfile.ZIP_DEFLATED) as zf:
        for src, dst_name in [
            (core_ts4, 'SimKit_Core.ts4script'),
            (core_pkg_dst, 'SimKit_Core.package'),
            (panel_exe, 'SimKit_Panel.exe'),
            (clean_inst_tmp, 'SimKit_installed.json'),
            (os.path.join(PROJ, 'README.md'), 'README.txt'),
        ]:
            zf.write(src, 'SimKit/' + dst_name)
    print('  built SimKit_Clean.zip (Core + Panel, no modules): {:,} bytes'.format(os.path.getsize(clean_zip)))


def _read_version(rel_path, pattern):
    text = open(os.path.join(PROJ, rel_path), encoding='utf-8').read()
    m = re.search(pattern, text)
    return m.group(1) if m else None


def _ver_tuple(v):
    return tuple(int(x) for x in re.findall(r'\d+', v or ''))


# The panel and the core keep their own version numbers: a release that only changes modules leaves them
# as they are, so players are not sent a panel or core update for nothing.
PANEL_VERSION = _read_version(os.path.join('wpf_app', 'Models.cs'), r'PanelVersion\s*=\s*"([^"]+)"')
CORE_VERSION = _read_version(os.path.join('core', 'simkit_core', 'registry.py'), r"CORE_VERSION\s*=\s*'([^']+)'")


def check_versions():
    """Stop the build when the version numbers are missing or newer than the suite (release tag) version."""
    for label, ver in (('wpf_app/Models.cs PanelVersion', PANEL_VERSION),
                       ('core/simkit_core/registry.py CORE_VERSION', CORE_VERSION)):
        if not ver:
            raise RuntimeError('{} not found'.format(label))
        if _ver_tuple(ver) > _ver_tuple(SUITE_VERSION):
            raise RuntimeError('{} is {}, newer than SUITE_VERSION {}'.format(label, ver, SUITE_VERSION))
    tag = os.environ.get('GITHUB_REF_NAME', '')
    if os.environ.get('GITHUB_REF_TYPE') == 'tag' and tag != 'v' + SUITE_VERSION:
        raise RuntimeError('release tag {} does not match SUITE_VERSION {}'.format(tag, SUITE_VERSION))
    if sys.version_info[:2] != (3, 7):
        raise RuntimeError('build with Python 3.7 (the game runs 3.7); this is {}'.format(sys.version.split()[0]))


def main():
    check_versions()
    if os.path.isdir(DIST_DIR):
        shutil.rmtree(DIST_DIR)

    print('1) Compiling lightweight C# WPF SimKit_Panel.exe (.NET 4.8)...')
    build_wpf_exe()

    print('2) Running automated tests under Python 3.7...')
    subprocess.check_call([sys.executable, os.path.join(PROJ, 'tests', 'test_simkit.py')])

    print('3) Compiling SimKit Core + all modules under Python 3.7...')
    compile_py37_step()

    print('4) Generating catalog.json and SimKit_Release.zip...')
    build_catalog()
    print('SIMKIT BUILD COMPLETE!')


if __name__ == '__main__':
    main()
