"""SimKit Module: WW intimacy raises the relationship (WW 亲密增进关系)."""
from simkit_core import log, registry

MODULE_ID = 'ww_relationship'
MODULE_NAME = 'WW 亲密增进关系'
MODULE_VERSION = '1.0.2'

try:
    from simkit_ww_relationship import config
    from simkit_ww_relationship.gain import RUNNER

    def _on_zone_load():
        config.load()
        RUNNER.start()

    def _on_poll():
        if config.has_disk_changed():
            config.load()

    def _on_set_enabled(enabled):
        if enabled:
            config.load()
            RUNNER.start()
        else:
            RUNNER.stop()

    registry.register_module(
        mod_id=MODULE_ID,
        name=MODULE_NAME,
        version=MODULE_VERSION,
        on_zone_load=_on_zone_load,
        on_poll=_on_poll,
        on_set_enabled=_on_set_enabled,
    )
except Exception:
    log.error('SimKit WW relationship module failed to load')
