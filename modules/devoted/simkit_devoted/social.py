"""The social interactions this module starts (proposal, wedding ceremony, fight with a rival), and the proposals that
are always accepted."""
import services

from simkit_core import game, log
from simkit_core.injector import inject_method
from simkit_devoted import rel

PROPOSE = (26139, 'mixer_social_Propose_targeted_romance_relationship')
CEREMONY = (14094, 'sim_HaveWedding_Field_Groom')     # the game's "elope": vows, rings, kiss, then married
FIGHT = (26138, 'mixer_social_Fight_targeted_mean')
CHAT = (13998, 'sim_Chat')     # the conversation a social interaction runs in

_found = {}
_agreed = set()     # (proposing Sim id, other Sim id): the player already said yes
_quiet = set()      # frozenset of the two Sim ids: their ceremony has no wedding music


def _interaction(which):
    if which in _found:
        return _found[which]
    guid, name = which
    out = None
    try:
        import sims4.resources
        mgr = services.get_instance_manager(sims4.resources.Types.INTERACTION)
        out = mgr.get(guid)
        if game.affordance_name(out) != name:
            out = next((t for t in mgr.types.values() if game.affordance_name(t) == name), None)
    except Exception:
        game.warn_once(('dv_social', name), '[devoted] could not look up ' + name)
    if out is None:
        log.info('[devoted] {} not found in this version of the game'.format(name))
    _found[which] = out
    return out


def _start(which, sim, target):
    """Queue a social interaction from sim to target, without the game's own conditions for it.
    Returns the queued interaction, or None."""
    affordance = _interaction(which)
    is_super = bool(getattr(affordance, 'is_super', False))
    runs_in = affordance if is_super else _interaction(CHAT)
    if affordance is None or runs_in is None:
        return None
    try:
        from event_testing.results import TestResult
        from interactions.aop import AffordanceObjectPair
        from interactions.context import InteractionContext
        context = game.make_context(sim, InteractionContext.SOURCE_SCRIPT)
        extra = {} if is_super else {'push_super_on_prepare': True}
        aop = AffordanceObjectPair(affordance, target, runs_in, None, **extra)
        made = aop.interaction_factory(context)
        if not made:
            return None
        inter = made.interaction
        inter.test = lambda *a, **k: TestResult(True)     # tested again when its turn in the queue comes
        if not AffordanceObjectPair.execute_interaction(inter):
            return None
        return inter
    except Exception:
        log.error('[devoted] could not start ' + which[1])
        return None


def propose(sim, target):
    _agreed.add((sim.sim_id, target.sim_id))
    return _start(PROPOSE, sim, target)


def ceremony(sim, target):
    _quiet.add(frozenset((sim.sim_id, target.sim_id)))
    return _start(CEREMONY, sim, target)


def in_ceremony(sim):
    return any('havewedding' in game.affordance_name(getattr(si, 'affordance', None)).lower()
               for si, _running in game.sim_interactions(sim))


def is_quiet(interaction):
    if 'havewedding' not in game.affordance_name(getattr(interaction, 'affordance', None)).lower():
        return False
    ids = (getattr(getattr(interaction, 'sim', None), 'sim_id', None),
           getattr(getattr(interaction, 'target', None), 'sim_id', None))
    return frozenset(ids) in _quiet


try:
    from interactions.utils.audio import TunableAudioSting

    @inject_method(TunableAudioSting, '_do_behavior')
    def _play_sting(original, self, *args, **kwargs):
        if is_quiet(getattr(self, 'interaction', None)):
            return None
        return original(self, *args, **kwargs)
except Exception:
    game.warn_once('dv_music', '[devoted] could not hook the wedding music')


def can_fight(info_a, info_b):
    """Teens or older, not a teen with an adult, nobody pregnant."""
    try:
        if not (game.is_teen_or_older(info_a) and game.is_teen_or_older(info_b)):
            return False
        if bool(getattr(info_a, 'is_teen', False)) != bool(getattr(info_b, 'is_teen', False)):
            return False
        return not any(getattr(getattr(i, 'pregnancy_tracker', None), 'is_pregnant', False) for i in (info_a, info_b))
    except Exception:
        return False


def fight(sim, target):
    if not can_fight(sim.sim_info, target.sim_info):
        return None
    return _start(FIGHT, sim, target)


def stop_fight(inter):
    for si in (inter, getattr(inter, 'super_interaction', None)):
        if si is not None and not getattr(si, 'is_finishing', False):
            game.cancel(si, 'SimKit devoted: the player stopped the fight', as_user=True)


# ---- the devoted Sim accepts every proposal from their object of devotion ----

def engaged_outcome(outcome):
    """(result, index) of an outcome of a proposal that ends in an engagement, else None."""
    fallback = [f.outcome for f in outcome._fallback_outcomes]
    prioritized = [p.outcome for p in outcome._prioritized_tested_outcomes]
    tested = [p.outcome for t in outcome._tested_outcomes for p in t.potential_outcomes]
    for i, o in enumerate(fallback + prioritized + tested):
        if any('engaged' in game.affordance_name(l).lower() for l in getattr(o, 'loot_list', None) or ()):
            return o, i + 1
    return None


def must_accept(interaction):
    from simkit_devoted import block
    if 'propose' not in game.affordance_name(getattr(interaction, 'affordance', None)).lower():
        return False
    actor, target = getattr(interaction, 'sim', None), getattr(interaction, 'target', None)
    if actor is None or getattr(target, 'sim_info', None) is None or not block.module_enabled():
        return False
    return block.devoted_map().get(target.sim_id) == actor.sim_id or (actor.sim_id, target.sim_id) in _agreed


try:
    from interactions.utils.outcome import InteractionOutcomeTestBased

    @inject_method(InteractionOutcomeTestBased, 'decide')
    def _decide(original, self, interaction, update_global_outcome_result=False, **kwargs):
        try:
            found = engaged_outcome(self) if must_accept(interaction) else None
            if found is not None:
                self._selected_outcome, self._selected_outcome_index = found
                interaction.store_result_for_outcome(self, found[0].outcome_result)
                if update_global_outcome_result:
                    interaction.global_outcome_result = found[0].outcome_result
                log.info('[devoted] {} accepts the proposal of {}'.format(
                    game.sim_name(interaction.target.sim_info), game.sim_name(interaction.sim.sim_info)))
                return None
        except Exception:
            game.warn_once('dv_accept', '[devoted] could not make the devoted Sim accept')
        return original(self, interaction, update_global_outcome_result=update_global_outcome_result, **kwargs)
except Exception:
    game.warn_once('dv_outcome', '[devoted] could not hook proposals')
