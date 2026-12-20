"""WW intimacy raises the relationship.

Every Sim minute we look at which Sims are in a WickedWhims sex scene (recognised by the interaction's name) and
who is in it with whom. When a scene between two Sims ends, their shared romance and friendship rise by the
amounts set on the settings page. The game keeps one shared value per pair, so it is raised once per pair.
"""
import alarms
import date_and_time

from simkit_core import game, log, registry
from simkit_ww_relationship import config

MODULE_ID = 'ww_relationship'
END_AFTER_TICKS = 2          # a scene counts as over once neither Sim has been in it for this many checks
NEAR_METERS = 2.5
WW_SEX_WORDS = ('sex', 'woohoo')


def is_ww_name(name):
    n = (name or '').lower()
    return 'wickedwhims' in n or 'turbodriver' in n or n.startswith('ww') or '_ww_' in n


def is_ww_sex_name(name):
    n = (name or '').lower()
    return is_ww_name(n) and any(w in n for w in WW_SEX_WORDS)


def _target_ids(si, actor):
    sims, objs = set(), set()
    tgt = getattr(si, 'target', None)
    if tgt is not None and tgt is not actor:
        if getattr(tgt, 'sim_info', None) is not None:
            sims.add(tgt.sim_id)
        else:
            oid = getattr(tgt, 'id', None)
            if oid is not None:
                objs.add(oid)
    try:
        from interactions import ParticipantType
        for p in si.get_participants(ParticipantType.TargetSim) or ():
            if getattr(p, 'sim_info', None) is not None and p is not actor:
                sims.add(p.sim_id)
    except Exception:
        pass
    return sims, objs


def _tracks():
    from relationships.relationship_track import RelationshipTrack
    return RelationshipTrack.FRIENDSHIP_TRACK, RelationshipTrack.ROMANCE_TRACK


def add_gain(info_a, id_b, romance, friendship):
    """Raise the shared romance / friendship between two Sims (once: the value is shared)."""
    fri, rom = _tracks()
    tr = info_a.relationship_tracker
    if romance > 0:
        tr.add_relationship_score(id_b, romance, rom)
    if friendship > 0:
        tr.add_relationship_score(id_b, friendship, fri)


class WWRelationshipRunner:

    def __init__(self):
        self.alarm = None
        self.tick_no = 0
        self.encounters = {}      # frozenset({id_a, id_b}) -> last tick seen together
        self.sims = {}            # sim id -> sim (for the end of an encounter)
        self._logged = set()

    def start(self):
        self.stop()
        if not registry.is_module_enabled(MODULE_ID):
            return
        self.alarm = alarms.add_alarm(self, date_and_time.create_time_span(minutes=1), self._on_alarm, repeating=True)
        log.info('[ww_relationship] started')

    def stop(self):
        if self.alarm is not None:
            try:
                alarms.cancel_alarm(self.alarm)
            except Exception:
                pass
            self.alarm = None
        self.encounters = {}

    def _on_alarm(self, _handle):
        try:
            self.tick()
        except Exception:
            log.error('[ww_relationship] tick failed')

    def _in_scene(self):
        """sim id -> (sim, set of partner sim ids it names, set of object ids it uses)."""
        out = {}
        for sim in game.instanced_sims():
            for si, running in game.sim_interactions(sim):
                if not running:
                    continue
                name = game.affordance_name(getattr(si, 'affordance', None))
                if is_ww_name(name) and name not in self._logged and len(self._logged) < 500:
                    self._logged.add(name)
                    log.info('[ww_relationship] seen WW interaction {}{}'.format(
                        name, ' (counted as intimacy)' if is_ww_sex_name(name) else ''))
                if not is_ww_sex_name(name):
                    continue
                sims, objs = _target_ids(si, sim)
                entry = out.setdefault(sim.sim_id, (sim, set(), set()))
                entry[1].update(sims)
                entry[2].update(objs)
        return out

    def tick(self):
        self.tick_no += 1
        scene = self._in_scene()
        ids = sorted(scene)
        for i, a in enumerate(ids):
            sa, pa, oa = scene[a]
            self.sims[a] = sa
            for b in ids[i + 1:]:
                sb, pb, ob = scene[b]
                together = b in pa or a in pb or bool(oa & ob)
                # Only when neither Sim names a partner or an object do we fall back to "standing close together".
                if not together and not (pa or pb or oa or ob):
                    try:
                        together = game.distance(sa, sb) <= NEAR_METERS
                    except Exception:
                        together = False
                if together:
                    self.encounters[frozenset((a, b))] = self.tick_no
        for key, last in list(self.encounters.items()):
            if self.tick_no - last >= END_AFTER_TICKS:
                del self.encounters[key]
                self._finish(key)

    def _finish(self, key):
        a, b = sorted(key)
        sa, sb = self.sims.get(a), self.sims.get(b)
        if sa is None or sb is None:
            return
        cfg = config.get()
        rom, fri = float(cfg.get('romance_gain', 0)), float(cfg.get('friendship_gain', 0))
        if rom <= 0 and fri <= 0:
            return
        try:
            add_gain(sa.sim_info, b, rom, fri)
            log.info('[ww_relationship] {} and {}: romance +{:g}, friendship +{:g}'.format(
                game.sim_name(sa.sim_info), game.sim_name(sb.sim_info), rom, fri))
        except Exception:
            game.warn_once('ww_gain', '[ww_relationship] could not raise the relationship')


RUNNER = WWRelationshipRunner()
