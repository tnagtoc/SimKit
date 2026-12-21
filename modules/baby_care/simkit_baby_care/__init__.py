"""SimKit Module: Better Baby & Toddler Care (更好的婴幼儿照顾)."""
from simkit_core import log, registry

MODULE_ID = 'baby_care'
MODULE_NAME = '更好的婴幼儿照顾'
MODULE_VERSION = '1.0.3'

try:
    from simkit_baby_care import config
    from simkit_baby_care.care import RUNNER

    def _on_zone_load():
        config.load()
        RUNNER.start()

    def _on_poll():
        if config.has_disk_changed():
            log.info('[baby_care] config changed on disk; hot-reloading')
            config.load()
            RUNNER.start()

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
        get_live_sim_state=RUNNER.live_sim_state,
        on_set_enabled=_on_set_enabled,
    )
except Exception:
    log.error('SimKit Better Baby Care module failed to load')
