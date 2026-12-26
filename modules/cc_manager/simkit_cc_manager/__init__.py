"""SimKit Module: CC 管理 (choose CAS custom content in the game; it goes to a recycle bin after the game closes)."""
from simkit_core import log, registry

MODULE_ID = 'cc_manager'
MODULE_NAME = 'CC 管理'
MODULE_VERSION = '1.0.1'

try:
    from zone import Zone
    from simkit_core.injector import inject_method
    from simkit_cc_manager import recycle
    from simkit_cc_manager.library import LIBRARY

    _refreshed = []

    @inject_method(Zone, 'update')
    def _zone_update(original, self, *args, **kwargs):
        result = original(self, *args, **kwargs)
        LIBRARY.step()
        return result

    def _on_zone_load():
        from simkit_cc_manager import pie
        LIBRARY.start()
        pie.install()
        if not _refreshed:
            recycle.refresh()
            _refreshed.append(True)

    registry.register_module(
        mod_id=MODULE_ID,
        name=MODULE_NAME,
        version=MODULE_VERSION,
        on_zone_load=_on_zone_load,
    )
except Exception:
    log.error('SimKit CC manager module failed to load')
