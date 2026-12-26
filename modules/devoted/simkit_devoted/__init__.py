"""SimKit Module: Devoted Partner (忠诚伴侣)."""
from simkit_core import log, registry

MODULE_ID = 'devoted'
MODULE_NAME = '忠诚伴侣'
MODULE_VERSION = '1.1.2'

try:
    from simkit_devoted import config
    from simkit_devoted.devotion import RUNNER
    from simkit_devoted import block  # noqa: F401  (installs the interaction tests)
    from simkit_devoted import social  # noqa: F401  (accepting proposals)
    from simkit_devoted import attraction  # noqa: F401  (keeps attraction to others neutral)

    def _on_zone_load():
        config.load()
        RUNNER.start()

    def _on_poll():
        if config.has_disk_changed():
            log.info('[devoted] config changed on disk; reloading')
            config.load()
            RUNNER.on_config_changed()
        RUNNER.write_mini()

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
    log.error('SimKit Devoted Partner module failed to load')
