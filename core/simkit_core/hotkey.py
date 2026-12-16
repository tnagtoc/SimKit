"""Windows global hotkey + Zone.update hook for SimKit Core."""
import time

from simkit_core import game, log, registry

VK = {'ctrl': 17, 'control': 17, 'shift': 16, 'alt': 18}
VK.update({chr(c).lower(): c for c in range(65, 91)})
VK.update({str(d): 48 + d for d in range(10)})
VK.update({'f{}'.format(i): 111 + i for i in range(1, 13)})
POLL_SECONDS = 0.05


class Hotkey:

    def __init__(self):
        self.available = False
        self.keys = []
        self.combo = ''
        self.error = ''
        self._down = False
        self._last_poll = 0.0
        self._last_open = 0.0
        self._failures = 0
        try:
            import ctypes
            self._ctypes = ctypes
            self._user32 = ctypes.windll.user32
            self._kernel32 = ctypes.windll.kernel32
            from ctypes import wintypes
            self._user32.GetAsyncKeyState.restype = ctypes.c_short
            self._user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
            self._user32.GetForegroundWindow.restype = wintypes.HWND
            self._user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
            self._pid = self._kernel32.GetCurrentProcessId()
            self.available = True
        except Exception as e:
            self.available = False
            self.error = repr(e)

    def configure(self):
        combo = str(registry.hub_config().get('menu_hotkey', 'ctrl+shift+m')).lower().replace(' ', '')
        keys = [VK.get(k) for k in combo.split('+') if k]
        if not keys or None in keys:
            combo = 'ctrl+shift+m'
            keys = [17, 16, ord('M')]
        self.combo = combo
        self.keys = keys
        log.info('SimKit hotkey {}: {}'.format(
            combo.upper(), 'ready' if self.available else 'unavailable ({})'.format(self.error)))

    def _game_in_front(self):
        pid = self._ctypes.c_ulong(0)
        self._user32.GetWindowThreadProcessId(self._user32.GetForegroundWindow(), self._ctypes.byref(pid))
        return pid.value == self._pid

    def poll(self):
        if not self.available or not self.keys:
            return False
        now = time.monotonic()
        if now - self._last_poll < POLL_SECONDS:
            return False
        self._last_poll = now
        try:
            down = all(self._user32.GetAsyncKeyState(k) & 32768 for k in self.keys)
            pressed = down and not self._down
            self._down = down
            if pressed and now - self._last_open > 0.75 and self._game_in_front():
                self._last_open = now
                return True
        except Exception:
            self._failures += 1
            if self._failures >= 3:
                self.available = False
                log.error('SimKit hotkey stopped working')
        return False


HOTKEY = Hotkey()


def on_game_update():
    from simkit_core import external_ui
    if HOTKEY.poll():
        external_ui.open_panel()
    external_ui.poll_background()
    try:
        from simkit_core import mod_bridge
        mod_bridge.poll_fast()
    except Exception:
        game.warn_once('mod_bridge_fast', 'mod_bridge fast poll failed')


def install():
    try:
        from zone import Zone
        from simkit_core.injector import inject_method

        @inject_method(Zone, 'update')
        def _zone_update(original, self, *args, **kwargs):
            result = original(self, *args, **kwargs)
            try:
                on_game_update()
            except Exception:
                game.warn_once('hotkey_tick', 'SimKit zone update hook failed')
            return result
    except Exception:
        HOTKEY.available = False
        log.error('could not hook Zone.update')
