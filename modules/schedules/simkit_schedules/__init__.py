"""SimKit Module: Schedules — scheduled routines, forced eating, and quick-meal blocking."""
from simkit_core import log, registry

MODULE_ID = 'schedules'
MODULE_NAME = '模拟人日程表'
MODULE_VERSION = '1.0.10'

try:
    from simkit_schedules import autonomy_block, config
    from simkit_schedules.runner import RUNNER

    def _on_zone_load():
        RUNNER.reload(from_disk=True)
        RUNNER.start()

    def _on_poll():
        if config.has_disk_changed():
            log.info('[schedules] config changed on disk; hot-reloading')
            RUNNER.reload(from_disk=True)
            RUNNER.start()

    def _on_set_enabled(enabled):
        if enabled:
            RUNNER.reload(from_disk=True)
            RUNNER.start()
        else:
            RUNNER.stop()
            RUNNER.states.clear()
            RUNNER.showers.clear()
            autonomy_block.clear_cache()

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
    log.error('SimKit Schedules module failed to load')
