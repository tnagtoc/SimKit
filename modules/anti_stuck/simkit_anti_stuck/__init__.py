"""SimKit Module: 防卡住 (resets a Sim who is stuck, so the schedule and the game's autonomy can give them something to do)."""
from simkit_core import log, registry

MODULE_ID = 'anti_stuck'
MODULE_NAME = '防卡住'
MODULE_VERSION = '1.0.3'

try:
    from simkit_anti_stuck import watcher

    def _on_zone_load():
        watcher.WATCHER.clear()

    def _on_poll():
        watcher.WATCHER.tick()

    def _on_set_enabled(enabled):
        watcher.WATCHER.clear()

    registry.register_module(
        mod_id=MODULE_ID,
        name=MODULE_NAME,
        version=MODULE_VERSION,
        on_zone_load=_on_zone_load,
        on_poll=_on_poll,
        on_set_enabled=_on_set_enabled,
    )
except Exception:
    log.error('SimKit anti-stuck module failed to load')
