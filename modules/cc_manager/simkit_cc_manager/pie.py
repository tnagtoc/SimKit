"""Sim click option 'CC 管理...'. Its tuning is in SimKit_CCManager.package."""
import services
import sims4.resources
from event_testing.results import TestResult
from interactions.base.immediate_interaction import ImmediateSuperInteraction
from sims4.localization import LocalizationHelperTuning

from simkit_core import game, log, registry

INTERACTION_ID = 0xB4E2A91C7D3F5082


class SimKitCCManagerInteraction(ImmediateSuperInteraction):

    @classmethod
    def _test(cls, target, context, **kwargs):
        if not registry.is_module_enabled('cc_manager'):
            return TestResult(False, 'cc_manager is switched off')
        return super()._test(target, context, **kwargs)

    def _run_interaction_gen(self, timeline):
        try:
            from simkit_cc_manager import menu
            menu.open_menu((self.target or self.sim).sim_info)
        except Exception:
            log.error('[cc_manager] could not open the menu')
        yield from super()._run_interaction_gen(timeline)


def install():
    from simkit_core.pie import _sim_object_tuning
    aff = services.get_instance_manager(sims4.resources.Types.INTERACTION).get(INTERACTION_ID)
    sim_tuning = _sim_object_tuning()
    if aff is None or sim_tuning is None:
        game.warn_once('cc_pie', '[cc_manager] click option not found: is SimKit_CCManager.package next to SimKit_CCManager.ts4script?')
        return
    aff.display_name = lambda *a, **k: LocalizationHelperTuning.get_raw_text('CC 管理...')
    if aff not in sim_tuning._super_affordances:
        sim_tuning._super_affordances = tuple(sim_tuning._super_affordances) + (aff,)
