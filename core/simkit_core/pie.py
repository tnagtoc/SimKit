"""Minimal Sim click option: 'SimKit 模组面板...' opens the unified external desktop panel."""
import services
import sims4.resources
from interactions.base.immediate_interaction import ImmediateSuperInteraction
from sims4.localization import LocalizationHelperTuning

from simkit_core import game, log

OPEN_PANEL_ID = 0xB4E2A91C7D3F5081
_installed = []


def _label(*_, **__):
    return LocalizationHelperTuning.get_raw_text('SimKit 模组面板...')


class SimKitOpenPanelInteraction(ImmediateSuperInteraction):

    def _run_interaction_gen(self, timeline):
        try:
            from simkit_core import external_ui
            external_ui.open_panel()
        except Exception:
            log.error('could not open SimKit panel from Sim click')
        yield from super()._run_interaction_gen(timeline)


def _find_affordance():
    try:
        aff = services.get_instance_manager(sims4.resources.Types.INTERACTION).get(OPEN_PANEL_ID)
        if aff is not None:
            return aff
    except Exception:
        pass
    try:
        mgr = services.affordance_manager()
        key = sims4.resources.get_resource_key(OPEN_PANEL_ID, sims4.resources.Types.INTERACTION)
        return mgr.get(key)
    except Exception:
        return None


def _sim_object_tuning():
    try:
        mgr = services.get_instance_manager(sims4.resources.Types.OBJECT)
        for t in mgr.types.values():
            if getattr(t, '__name__', '') == 'object_sim':
                return t
    except Exception:
        pass
    try:
        mgr = services.get_instance_manager(sims4.resources.Types.OBJECT)
        return mgr.get(14965)
    except Exception:
        return None


def install():
    if _installed:
        return True
    try:
        aff = _find_affordance()
        if aff is None:
            game.warn_once('pie_missing', 'SimKit click option not found: is SimKit_Core.package next to SimKit_Core.ts4script?')
            return False
        aff.display_name = _label
        sim_tuning = _sim_object_tuning()
        if sim_tuning is None:
            game.warn_once('pie_sim', 'could not find Sim object tuning')
            return False
        if aff not in sim_tuning._super_affordances:
            sim_tuning._super_affordances = tuple(sim_tuning._super_affordances) + (aff,)
        _installed.append(True)
        log.info('click a Sim -> "SimKit 模组面板..." is ready')
        return True
    except Exception:
        log.error('could not install SimKit pie menu option')
        return False
