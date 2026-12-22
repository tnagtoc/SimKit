"""SimKit Module: 运行诊断 (always-on recorder of the last ~30 minutes)."""
from simkit_core import log, registry

MODULE_ID = 'diagnostics'
MODULE_NAME = '运行诊断'
MODULE_VERSION = '1.0.2'

try:
    from simkit_diagnostics import recorder

    def _on_zone_load():
        recorder.install()
        recorder.add('--- entered a lot ---')
        recorder.snapshot()
        recorder.write()

    def _on_poll():
        recorder.poll()

    def _on_set_enabled(enabled):
        if enabled:
            recorder.install()
            recorder.add('--- recording turned on ---')
        else:
            recorder.add('--- recording turned off ---')
            recorder.write()

    registry.register_module(
        mod_id=MODULE_ID,
        name=MODULE_NAME,
        version=MODULE_VERSION,
        on_zone_load=_on_zone_load,
        on_poll=_on_poll,
        on_set_enabled=_on_set_enabled,
    )
except Exception:
    log.error('SimKit diagnostics module failed to load')
