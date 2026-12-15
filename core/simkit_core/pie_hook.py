"""Hooks object tuning loading so the SimKit click option is attached to every Sim."""
from simkit_core import log

_hooked = []


def install_hook():
    if _hooked:
        return
    try:
        from sims4.resources import Types
        from sims4.tuning.instance_manager import InstanceManager
        from simkit_core.injector import inject_method

        @inject_method(InstanceManager, 'load_data_into_class_instances')
        def _load(original, self, *args, **kwargs):
            result = original(self, *args, **kwargs)
            try:
                if getattr(self, 'TYPE', None) == Types.OBJECT:
                    from simkit_core import pie
                    pie.install()
            except Exception:
                log.error('could not inject SimKit click option at load')
            return result

        _hooked.append(True)
    except Exception:
        log.error('could not hook InstanceManager for SimKit')
