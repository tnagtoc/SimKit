"""100% portable bridge between SimKit_Core and SimKit_Panel.exe."""
import json
import os
import time

from simkit_core import game, log, paths, registry

WINDOW_TITLE = 'SimKit 模组中心'

_last_live_write = 0.0
_last_bg_poll = 0.0


def notify(title, text):
    """Lightweight Sims 4 corner toast notification."""
    try:
        import services
        from sims4.localization import LocalizationHelperTuning
        from ui.ui_dialog_notification import UiDialogNotification

        client = services.client_manager().get_first_client()
        owner = (client.active_sim or getattr(client, 'active_sim_info', None)) if client else None
        dialog = UiDialogNotification.TunableFactory().default(
            owner,
            text=lambda *a, **k: LocalizationHelperTuning.get_raw_text(str(text)),
            title=lambda *a, **k: LocalizationHelperTuning.get_raw_text(str(title)),
        )
        dialog.show_dialog()
    except Exception:
        game.warn_once('notify_ui', 'could not show notification')


def _focus_existing_window():
    try:
        import ctypes
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, WINDOW_TITLE)
        if hwnd:
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
            return True
    except Exception:
        pass
    return False


def open_panel():
    """Focus the running SimKit_Panel.exe window, or launch it from Mods\\SimKit."""
    write_live_state(force=True)
    if _focus_existing_window():
        log.info('focused SimKit_Panel window')
        return True

    exe = paths.panel_exe_path()
    if not os.path.exists(exe):
        log.info('SimKit_Panel.exe not found at {}'.format(exe))
        notify('SimKit', '未找到 SimKit_Panel.exe，请确认它与 SimKit_Core.ts4script 在同一文件夹内。')
        return False

    try:
        import ctypes
        args = '"{}"'.format(paths.mod_dir())
        rc = ctypes.windll.shell32.ShellExecuteW(
            None, 'open', exe, args, paths.mod_dir(), 1
        )
        if int(rc) > 32:
            log.info('launched SimKit_Panel.exe')
            return True
        log.info('ShellExecuteW returned {} for {}'.format(rc, exe))
    except Exception:
        log.error('could not launch SimKit_Panel.exe')
    notify('SimKit', '无法自动启动面板，请双击 Mods\\SimKit\\SimKit_Panel.exe')
    return False


def _pct_int(v):
    if v is None:
        return None
    return int(round(max(0.0, min(1.0, float(v))) * 100))


def write_live_state(force=False):
    """Export current game time, loaded modules, household/lot Sims, motives & module statuses."""
    global _last_live_write
    now_mono = time.monotonic()
    if not force and (now_mono - _last_live_write) < 2.0:
        return
    _last_live_write = now_mono

    try:
        import services
        ts = services.time_service()
        sim_now = getattr(ts, 'sim_now', None) if ts else None
        if sim_now is not None:
            sim_time = '{:02d}:{:02d}'.format(int(sim_now.hour()), int(sim_now.minute()))
            sim_day = int(sim_now.day())
        else:
            sim_time = '--:--'
            sim_day = 0

        instanced_by_id = {}
        for sim in game.instanced_sims():
            instanced_by_id[sim.sim_id] = sim

        infos = []
        seen = set()
        for info in game.active_household_infos():
            if info.sim_id not in seen:
                seen.add(info.sim_id)
                infos.append(info)
        for sim in instanced_by_id.values():
            info = getattr(sim, 'sim_info', None)
            if info is not None and info.sim_id not in seen:
                seen.add(info.sim_id)
                infos.append(info)

        mods = registry.iter_modules()
        sims_out = []
        for info in infos:
            sid = info.sim_id
            sim = instanced_by_id.get(sid)
            name = game.sim_name(info)
            cur_action = ''
            if sim is not None:
                try:
                    fallback_act = ''
                    for si, is_run in game.sim_interactions(sim):
                        if is_run:
                            an = game.affordance_name(getattr(si, 'affordance', None))
                            if not game.is_idle_or_posture(si):
                                cur_action = an
                                break
                            if not fallback_act:
                                fallback_act = an
                    if not cur_action:
                        cur_action = fallback_act
                except Exception:
                    pass

            entry = {
                'id': sid,
                'name': name,
                'age': game.age_name(info),
                'in_household': game.in_active_household(info),
                'instanced': sim is not None,
                'hunger': _pct_int(game.motive_percent(info, 'motive_Hunger')),
                'energy': _pct_int(game.motive_percent(info, 'motive_Energy')),
                'hygiene': _pct_int(game.motive_percent(info, 'motive_Hygiene')),
                'current_action': cur_action,
                'schedules': [],
                'task': None,
                'mode': None,
                'status': 'free',
                'note': '',
            }
            # Merge per-Sim live info contributed by active modules (e.g. schedules)
            for m in mods:
                fn = m.get('get_live_sim_state')
                if fn and registry.is_module_enabled(m['id']):
                    try:
                        extra = fn(info, sim)
                        if isinstance(extra, dict):
                            entry.update(extra)
                    except Exception:
                        pass
            sims_out.append(entry)

        sims_out.sort(key=lambda x: (0 if x['in_household'] else 1, x['name']))

        game_locale = ''
        try:
            from simkit_core import mod_bridge
            game_locale = mod_bridge.get_game_locale()
        except Exception:
            pass

        payload = {
            'updated_at': time.time(),
            'core_version': registry.CORE_VERSION,
            'sim_time': sim_time,
            'sim_day': sim_day,
            'game_locale': game_locale,
            'loaded_modules': registry.loaded_modules_summary(),
            'sims': sims_out,
        }
        path = paths.live_path()
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        game.warn_once('live_write', 'could not write SimKit_live.json')


def poll_background():
    """Called from Zone.update (even while paused) to hot-reload hub & module configs."""
    global _last_bg_poll
    now_mono = time.monotonic()
    if (now_mono - _last_bg_poll) < 1.0:
        return
    _last_bg_poll = now_mono
    try:
        registry.poll_all()
        if (now_mono - _last_live_write) >= 3.0:
            write_live_state(force=True)
    except Exception:
        pass
