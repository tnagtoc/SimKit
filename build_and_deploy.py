"""One-click SimKit builder:
1) Compiles lightweight C# WPF SimKit_Panel.exe (.NET 4.8, ~160KB, all icons embedded)
2) Runs automated Python 3.7 tests
3) Compiles SimKit_Core.ts4script + every module in modules/<name>/ (skipping _template)
4) Generates dist/release_repo/ (ready to upload to GitHub Releases v{SUITE_VERSION}) + catalog.json with SHA-256
5) Copies catalog.json to repo root too (for raw/jsDelivr fallback)
6) Deploys cleanly to Mods\\SimKit (migrating legacy Mods\\SimSchedules config & backing up old folder to prevent duplicate mods!)
7) Creates dist/SimKit_Release.zip (starter pack users unzip straight into Mods\\)
"""
import glob
import hashlib
import json
import os
import py_compile
import shutil
import subprocess
import sys
import zipfile

SUITE_VERSION = '1.0.0'
REPO_RELEASE_BASE = 'https://github.com/tnagtoc/SimKit/releases/download/v{}/'.format(SUITE_VERSION)

PROJ = os.path.dirname(os.path.abspath(__file__))
PY37 = os.path.join(PROJ, 'tools', 'py37', 'python.exe')
CORE_SRC = os.path.join(PROJ, 'core')
MODULES_DIR = os.path.join(PROJ, 'modules')
WPF_SRC = os.path.join(PROJ, 'wpf_app')
ICONS_DIR = os.path.join(PROJ, 'assets', 'icons')
DIST_DIR = os.path.join(PROJ, 'dist')
REPO_DIST = os.path.join(DIST_DIR, 'release_repo')
BUILD_DIR = os.path.join(PROJ, '_build_tmp')

SIMS4_DOC = os.path.join(os.path.expanduser('~'), 'Documents', 'Electronic Arts', 'The Sims 4')
MODS_DIR = os.path.join(SIMS4_DOC, 'Mods')
MODS_TARGET = os.path.join(MODS_DIR, 'SimKit')
OLD_MODS_SCHED = os.path.join(MODS_DIR, 'SimSchedules')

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
        py37_zip = os.path.join(os.path.dirname(sys.executable), 'python37.zip')
        with zipfile.ZipFile(py37_zip) as z:
            for name in z.namelist():
                if name.startswith('ctypes/') and name.endswith('.pyc') and '/macholib/' not in name:
                    dest = os.path.join(BUILD_DIR, name)
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    with open(dest, 'wb') as f:
                        f.write(z.read(name))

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


def build_catalog_and_deploy():
    core_pkg_src = os.path.join(PROJ, 'package_src', 'SimKit_Core.package')
    core_pkg_dst = os.path.join(REPO_DIST, 'SimKit_Core.package')
    shutil.copy2(core_pkg_src, core_pkg_dst)

    core_ts4 = os.path.join(REPO_DIST, 'SimKit_Core.ts4script')
    panel_exe = os.path.join(REPO_DIST, 'SimKit_Panel.exe')

    # Package each module into module_<id>.zip for in-panel Store install/update
    catalog_modules = []
    installed_modules = {}
    built_module_files = []

    for mod_name in sorted(os.listdir(MODULES_DIR)):
        if mod_name.startswith('_'):
            continue
        mod_path = os.path.join(MODULES_DIR, mod_name)
        meta_path = os.path.join(mod_path, 'module.json')
        if not os.path.isfile(meta_path):
            continue
        meta = json.load(open(meta_path, encoding='utf-8'))
        mid = meta['id']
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

        entry = dict(meta)
        entry['files'] = files_in_mod
        entry['zip_url'] = REPO_RELEASE_BASE + mod_zip_name
        entry['sha256'] = sha256_file(mod_zip_path)
        entry['size'] = os.path.getsize(mod_zip_path)
        catalog_modules.append(entry)

        inst_entry = dict(meta)
        inst_entry['files'] = files_in_mod
        installed_modules[mid] = inst_entry
        built_module_files.append((mid, script_path, script_name))

    catalog = {
        'suite_version': SUITE_VERSION,
        'repo': 'https://github.com/tnagtoc/SimKit',
        'panel': {
            'version': SUITE_VERSION,
            'url': REPO_RELEASE_BASE + 'SimKit_Panel.exe',
            'sha256': sha256_file(panel_exe),
            'size': os.path.getsize(panel_exe),
            'changelog': 'SimKit 初始发布版：轻量自定义 WPF 面板、内置模块中心与在线更新器。',
        },
        'core': {
            'version': SUITE_VERSION,
            'changelog': 'SimKit Core v1.0.0：共享注册总线、配置热重载、实时状态同步与点击小人入口。',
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
    starter_module_ids = {'schedules'}
    release_installed_modules = {
        mid: entry for mid, entry in installed_modules.items() if mid in starter_module_ids
    }
    release_installed_manifest = {
        'core_version': SUITE_VERSION,
        'panel_version': SUITE_VERSION,
        'modules': release_installed_modules,
    }
    release_inst_tmp = os.path.join(DIST_DIR, 'SimKit_installed_release.json')
    with open(release_inst_tmp, 'w', encoding='utf-8') as f:
        json.dump(release_installed_manifest, f, indent=2, ensure_ascii=False)

    installed_manifest = {
        'core_version': SUITE_VERSION,
        'panel_version': SUITE_VERSION,
        'modules': installed_modules,
    }
    inst_tmp = os.path.join(DIST_DIR, 'SimKit_installed.json')
    with open(inst_tmp, 'w', encoding='utf-8') as f:
        json.dump(installed_manifest, f, indent=2, ensure_ascii=False)

    # Starter pack zip (Basic Edition: users unzip straight into Mods\)
    release_zip = os.path.join(DIST_DIR, 'SimKit_Release.zip')
    release_files = [
        (core_ts4, 'SimKit_Core.ts4script'),
        (core_pkg_dst, 'SimKit_Core.package'),
        (panel_exe, 'SimKit_Panel.exe'),
        (release_inst_tmp, 'SimKit_installed.json'),
        (os.path.join(PROJ, 'README.md'), 'README.txt'),
    ] + [(src, name) for mid, src, name in built_module_files if mid in starter_module_ids]

    with zipfile.ZipFile(release_zip, 'w', zipfile.ZIP_DEFLATED) as zf:
        for src, dst_name in release_files:
            zf.write(src, 'SimKit/' + dst_name)
    shutil.copy2(release_zip, os.path.join(REPO_DIST, 'SimKit_Release.zip'))
    print('  built SimKit_Release.zip (Basic Edition): {:,} bytes ({:.1f} KB)'.format(
        os.path.getsize(release_zip), os.path.getsize(release_zip) / 1024.0))

    # Local dev deploy keeps all built modules in Mods\SimKit
    starter_files = [
        (core_ts4, 'SimKit_Core.ts4script'),
        (core_pkg_dst, 'SimKit_Core.package'),
        (panel_exe, 'SimKit_Panel.exe'),
        (inst_tmp, 'SimKit_installed.json'),
        (os.path.join(PROJ, 'README.md'), 'README.txt'),
    ] + [(src, name) for _, src, name in built_module_files]

    # Deploy cleanly to Mods\SimKit: NEVER overwrite live .ts4script/.package while Sims 4 is running!
    os.makedirs(MODS_TARGET, exist_ok=True)
    game_running = _is_sims4_running()
    pending_dir = os.path.join(MODS_TARGET, '_pending_updates')
    if game_running:
        os.makedirs(pending_dir, exist_ok=True)
        print('  NOTE: The Sims 4 is running -> staging .ts4script/.package into _pending_updates (will auto-apply on game exit)')
    for src, dst_name in starter_files:
        is_game_asset = dst_name.lower().endswith(('.ts4script', '.package'))
        if game_running and is_game_asset:
            shutil.copy2(src, os.path.join(pending_dir, dst_name))
            continue
        dst = os.path.join(MODS_TARGET, dst_name)
        try:
            shutil.copy2(src, dst)
        except PermissionError:
            if dst_name.lower().endswith('.exe'):
                old_dst = dst + '.old'
                try:
                    if os.path.exists(old_dst):
                        os.remove(old_dst)
                    os.replace(dst, old_dst)
                    shutil.copy2(src, dst)
                    print('  replaced running {} via rename-swap (takes effect on next open)'.format(dst_name))
                except Exception as exc:
                    print('  NOTE: {} is currently open; close it and re-run build_and_deploy.py ({})'.format(dst_name, exc))
            else:
                os.makedirs(pending_dir, exist_ok=True)
                shutil.copy2(src, os.path.join(pending_dir, dst_name))
                print('  NOTE: {} is locked by The Sims 4; staged into _pending_updates'.format(dst_name))

    if game_running:
        panel_target = os.path.join(MODS_TARGET, 'SimKit_Panel.exe')
        if os.path.isfile(panel_target):
            try:
                DETACHED = 0x00000008
                NO_WIN = 0x08000000
                subprocess.Popen(
                    [panel_target, '--wait-apply', MODS_TARGET],
                    cwd=MODS_TARGET,
                    creationflags=DETACHED | NO_WIN,
                    close_fds=True,
                )
                print('  started silent background watcher -> will auto-apply _pending_updates as soon as The Sims 4 closes!')
            except Exception as exc:
                print('  NOTE: could not start exit watcher:', exc)

    # Safely migrate user's existing SimSchedules_config.json & move old Mods\SimSchedules out of Mods to prevent duplicate execution!
    if os.path.isdir(OLD_MODS_SCHED):
        old_cfg = os.path.join(OLD_MODS_SCHED, 'SimSchedules_config.json')
        new_cfg = os.path.join(MODS_TARGET, 'SimKit_Schedules_config.json')
        if os.path.exists(old_cfg) and not os.path.exists(new_cfg):
            shutil.copy2(old_cfg, new_cfg)
            print('  migrated existing schedule config -> SimKit_Schedules_config.json')
        backup_dir = os.path.join(SIMS4_DOC, 'SimSchedules_migrated_backup')
        try:
            if os.path.exists(backup_dir):
                shutil.rmtree(backup_dir)
            shutil.move(OLD_MODS_SCHED, backup_dir)
            print('  moved old Mods\\SimSchedules ->', backup_dir, '(prevents duplicate schedules)')
        except PermissionError:
            print('  NOTE: Mods\\SimSchedules is currently locked by The Sims 4; close the game and remove Mods\\SimSchedules so old & new schedules do not both run.')

    print('  deployed cleanly to:', MODS_TARGET)


def _is_sims4_running():
    try:
        out = subprocess.check_output(['tasklist', '/FI', 'IMAGENAME eq TS4_x64.exe'], text=True, stderr=subprocess.DEVNULL)
        return 'TS4_x64.exe' in out
    except Exception:
        return False


def main():
    if '--compile-step' in sys.argv:
        compile_py37_step()
        return

    print('1) Compiling lightweight C# WPF SimKit_Panel.exe (.NET 4.8)...')
    build_wpf_exe()

    print('2) Running automated tests under Python 3.7...')
    subprocess.check_call([PY37, os.path.join(PROJ, 'tests', 'test_simkit.py')])

    print('3) Compiling SimKit Core + all modules under Python 3.7...')
    subprocess.check_call([PY37, os.path.abspath(__file__), '--compile-step'])

    print('4) Generating catalog.json, SimKit_Release.zip, and deploying to Mods\\SimKit...')
    build_catalog_and_deploy()
    print('SIMKIT BUILD & DEPLOY COMPLETE!')


if __name__ == '__main__':
    main()
