"""SimKit Core - shared runtime, module registry, live bridge & panel launcher for The Sims 4."""
from simkit_core import log, registry

try:
    from zone import Zone
    from simkit_core import commands, external_ui, hotkey, pie_hook
    from simkit_core.injector import inject_method

    pie_hook.install_hook()
    try:
        from simkit_core import dialog_mirror
        dialog_mirror.install()
    except Exception:
        log.error('SimKit dialog mirror hook failed')

    @inject_method(Zone, 'on_loading_screen_animation_finished')
    def _on_zone_loaded(original, self, *args, **kwargs):
        result = original(self, *args, **kwargs)
        try:
            registry.on_zone_loaded()
            hotkey.HOTKEY.configure()
            from simkit_core import pie
            pie.install()
            external_ui.write_live_state(force=True)
        except Exception:
            log.error('SimKit Core failed on zone load')
        return result

    hotkey.install()
    log.info('SimKit Core v{} loaded'.format(registry.CORE_VERSION))
except Exception:
    log.error('SimKit Core failed to load')
