"""100% relative portable path helpers for the SimKit suite folder."""
import os

_base = None


def mod_dir():
    """Folder that holds SimKit_Core.ts4script (e.g. Mods\\SimKit)."""
    global _base
    if _base is None:
        p = os.path.abspath(os.path.dirname(__file__))
        while p and not os.path.isdir(p):
            parent = os.path.dirname(p)
            if parent == p:
                break
            p = parent
        _base = p
    return _base


def hub_config_path():
    return os.path.join(mod_dir(), 'SimKit_hub.json')


def installed_path():
    return os.path.join(mod_dir(), 'SimKit_installed.json')


def live_path():
    return os.path.join(mod_dir(), 'SimKit_live.json')


def cmd_path():
    return os.path.join(mod_dir(), 'SimKit_cmd.json')


def mod_menus_path():
    return os.path.join(mod_dir(), 'SimKit_mod_menus.json')


def dialog_path():
    """Live mirrored third-party Mod dialog (written by SimKit_Core, rendered by SimKit_Panel)."""
    return os.path.join(mod_dir(), 'SimKit_dialog.json')


def menu_state_path():
    """Live availability of imported third-party Mod menu entries."""
    return os.path.join(mod_dir(), 'SimKit_menu_state.json')


def log_path():
    return os.path.join(mod_dir(), 'SimKit_log.txt')


def panel_exe_path():
    return os.path.join(mod_dir(), 'SimKit_Panel.exe')


def module_config_path(mod_id):
    return os.path.join(mod_dir(), 'SimKit_{}_config.json'.format(mod_id))
