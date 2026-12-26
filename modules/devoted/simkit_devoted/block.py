"""A devoted Sim takes part in romance only with their object of devotion: every romantic or sexual
interaction between a devoted Sim and anyone else fails its test (so it is neither offered nor chosen).

A devoted Sim never cheats, so their object of devotion is never jealous over them: the game also starts that reaction
when someone else shows interest in the devoted Sim. (The devoted Sim can still be jealous over the other.)"""
from event_testing.results import TestResult
from interactions.base.super_interaction import SuperInteraction

from simkit_core import game, log
from simkit_core.injector import inject_classmethod, inject_method
from simkit_devoted import config, rel

_maps_for = [None, {}]
_logged = set()
calm_pairs = set()     # frozenset({devoted id, rival id}): the player stopped their fight, so they never fight again


def devoted_map():
    """devoted Sim id -> object of devotion id (rebuilt when the settings change)."""
    cfg = config.get()
    if _maps_for[0] is not cfg:
        _maps_for[0] = cfg
        _maps_for[1] = {d['id']: o['id'] for d, o in config.pairs()}
    return _maps_for[1]


def module_enabled():
    try:
        from simkit_core import registry
        return registry.is_module_enabled('devoted')
    except Exception:
        return True


def forbidden_pair(id_a, id_b):
    """True if a romantic act between these two Sims is not allowed."""
    m = devoted_map()
    if id_a in m and m[id_a] != id_b:
        return True
    if id_b in m and m[id_b] != id_a:
        return True
    return False


def _old_enough(sim):
    try:
        return game.is_teen_or_older(sim.sim_info)
    except Exception:
        return True


def block_reason(affordance, actor, target_sim):
    if actor is None or target_sim is None or actor is target_sim:
        return None
    if not devoted_map() or not module_enabled():
        return None
    name = game.affordance_name(affordance)
    if 'jealous' in name.lower() and devoted_map().get(target_sim.sim_id) == actor.sim_id:
        return 'SimKit 忠诚伴侣: a devoted Sim never cheats'
    if not rel.is_romantic_name(name):
        return None
    if not (_old_enough(actor) and _old_enough(target_sim)):
        return None
    if forbidden_pair(actor.sim_id, target_sim.sim_id):
        key = (actor.sim_id, target_sim.sim_id, name)
        if key not in _logged and len(_logged) < 2000:
            _logged.add(key)
            log.info('[devoted] blocked {} between {} and {}'.format(
                name, game.sim_name(actor.sim_info), game.sim_name(target_sim.sim_info)))
        return 'SimKit 忠诚伴侣: only loves their chosen partner'
    return None


def _target_sim(target, context):
    if getattr(target, 'sim_info', None) is not None:
        return target
    try:
        pick = getattr(context, 'pick', None)
        pt = getattr(pick, 'target', None) if pick is not None else None
        if getattr(pt, 'sim_info', None) is not None:
            return pt
    except Exception:
        pass
    return None


def _check(cls, target, context):
    try:
        actor = getattr(context, 'sim', None) if context is not None else None
        if calm_pairs and actor is not None and context.source == context.SOURCE_AUTONOMY \
                and 'social_fight' in game.affordance_name(cls).lower() \
                and frozenset((actor.sim_id, getattr(target, 'sim_id', None))) in calm_pairs:
            return TestResult(False, 'SimKit 忠诚伴侣: no more fights')
        reason = block_reason(cls, actor, _target_sim(target, context))
        if reason:
            return TestResult(False, reason)
    except Exception:
        game.warn_once('dv_test', '[devoted] interaction check failed')
    return None


def queue_reason(sim, interaction):
    """Why this interaction may not enter the Sim's queue, or None. Mods can queue things without the game's test, and
    joining others has a bed or a place as its target: here everyone taking part is known."""
    if sim is None or not devoted_map() or not module_enabled():
        return None
    affordance = getattr(interaction, 'affordance', None)
    name = game.affordance_name(affordance)
    romantic = rel.is_romantic_name(name)
    if not romantic and not rel.is_ww_interaction_name(name):
        return None
    for other in rel.si_other_sims(interaction, sim):
        if romantic:
            reason = block_reason(affordance, sim, other)
            if reason:
                return reason
        elif forbidden_pair(sim.sim_id, other.sim_id) and (name, sim.sim_id, other.sim_id) not in _logged:
            _logged.add((name, sim.sim_id, other.sim_id))
            log.info('[devoted] let through {} between {} and {}'.format(
                name, game.sim_name(sim.sim_info), game.sim_name(other.sim_info)))
    return None


def _queue_gate(original, self, interaction, *args, **kwargs):
    try:
        reason = queue_reason(self.sim, interaction)
        if reason:
            return TestResult(False, reason)
    except Exception:
        game.warn_once('dv_queue', '[devoted] queue check failed')
    return original(self, interaction, *args, **kwargs)


try:
    from interactions.interaction_queue import InteractionQueue
    inject_method(InteractionQueue, 'append')(_queue_gate)
    if hasattr(InteractionQueue, 'insert_next'):
        inject_method(InteractionQueue, 'insert_next')(_queue_gate)
except Exception:
    game.warn_once('dv_queue_hook', '[devoted] could not hook the interaction queue')


@inject_classmethod(SuperInteraction, '_test')
def _si_test(original, cls, target, context, *args, **kwargs):
    blocked = _check(cls, target, context)
    if blocked is not None:
        return blocked
    return original(cls, target, context, *args, **kwargs)


try:
    from interactions.base.mixer_interaction import MixerInteraction

    @inject_classmethod(MixerInteraction, '_test')
    def _mixer_test(original, cls, target, context, *args, **kwargs):
        blocked = _check(cls, target, context)
        if blocked is not None:
            return blocked
        return original(cls, target, context, *args, **kwargs)
except Exception:
    game.warn_once('dv_mixer', '[devoted] could not hook social interactions')
