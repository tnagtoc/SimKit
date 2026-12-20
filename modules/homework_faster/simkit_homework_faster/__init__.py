"""SimKit Module: Finish Homework Faster (更快地完成作业)."""
from simkit_core import log, registry

MODULE_ID = 'homework_faster'
MODULE_NAME = '更快地完成作业'
MODULE_VERSION = '1.0.5'

try:
    from simkit_homework_faster import config
    from simkit_homework_faster.speed import RUNNER
    from simkit_homework_faster import desk  # noqa: F401  (installs the desk-preference hook)

    def _on_zone_load():
        config.load()
        RUNNER.start()

    def _on_poll():
        if config.has_disk_changed():
            log.info('[homework_faster] config changed on disk; reloading')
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
    log.error('SimKit Finish Homework Faster module failed to load')
