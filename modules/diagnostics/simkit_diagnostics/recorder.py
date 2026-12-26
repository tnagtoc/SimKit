"""运行诊断: keeps the last ~30 minutes of what happened in the game and writes it to SimKit_diagnostic.txt.

Nothing here judges whether a Sim is stuck. It only records, all the time:
  * every interaction added to a Sim's queue: what, on what, its source (PIE_MENU = the player or a mod acting as
    the player, AUTONOMY, SCRIPT, ...) and which script mods were on the call stack when it was added (found from the
    .ts4script file each calling module was loaded from, e.g. SimKit_Schedules.ts4script or a WickedWhims file);
  * every cancel of a super interaction, with its reason and the script mods that asked for it;
  * every 10 real seconds: game time, clock speed, and for every Sim on the lot where they stand, what they are
    doing and what is queued;
  * the game's own exception reports and production log lines (the ones the released game still makes);
  * while a Sim is asleep: every broadcaster that reaches them (noise, smell, ... with the object or Sim making it
    and what that Sim is doing), every buff they get, and their energy when their sleep ends on its own.
Lines older than KEEP_SECONDS are dropped and the file is rewritten every WRITE_EVERY seconds, so it stays small and
always holds the latest minutes, whenever the Sims get stuck.
"""
import collections
import os
import sys
import time

from simkit_core import game, log, paths, registry

MODULE_ID = 'diagnostics'
FILE_NAME = 'SimKit_diagnostic.txt'
KEEP_SECONDS = 30 * 60
SNAPSHOT_EVERY = 10
WRITE_EVERY = 10
MAX_LINES = 20000
MAX_TEXT = 4000
OWN_SCRIPT = 'simkit_diagnostics.ts4script'

_lines = collections.deque()      # (real time, text)
BY_ATTR = '_simkit_diag_by'           # set on an interaction: the script mods that queued it
_state = {'installed': False, 'last_snap': 0.0, 'last_write': 0.0}
_seen_broadcasts = {}             # (sim id, broadcaster type, object id) -> real time last written
BROADCAST_REPEAT = 60


def file_path():
    return os.path.join(paths.mod_dir(), FILE_NAME)


def _enabled():
    try:
        return registry.is_module_enabled(MODULE_ID)
    except Exception:
        return False


def _game_time():
    try:
        import services
        return str(services.time_service().sim_now)
    except Exception:
        return '?'


def add(text):
    if len(text) > MAX_TEXT:
        text = text[:MAX_TEXT] + ' ...'
    now = time.time()
    _lines.append((now, '{} | {} | {}'.format(time.strftime('%H:%M:%S', time.localtime(now)), _game_time(), text)))
    while len(_lines) > MAX_LINES:
        _lines.popleft()


def _prune(now):
    while _lines and _lines[0][0] < now - KEEP_SECONDS:
        _lines.popleft()


def write():
    try:
        _prune(time.time())
        path = file_path()
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            f.write('SimKit 运行诊断 - 最近 {} 分钟（现实时间 | 游戏时间 | 内容）\n'.format(KEEP_SECONDS // 60))
            for _, text in _lines:
                f.write(text + '\n')
        os.replace(tmp, path)
    except Exception:
        game.warn_once('diag_write', 'could not write {}'.format(FILE_NAME))


def callers(skip=2):
    """Script mods (.ts4script files) on the call stack, innermost first, without this module itself."""
    names = []
    try:
        f = sys._getframe(skip)
    except Exception:
        return names
    n = 0
    while f is not None and n < 80:
        # Several script mods wrap the game's per-frame Zone.update (SimKit's core does too). Their frames sit
        # outside it on every stack, so they say nothing about who asked for this: stop at the game's own update.
        if f.f_code.co_name == 'update' and f.f_globals.get('__name__') == 'zone':
            break
        fn = f.f_globals.get('__file__') or ''
        i = fn.lower().find('.ts4script')
        if i >= 0:
            base = fn[:i + len('.ts4script')].replace('\\', '/').rsplit('/', 1)[-1]
            if base.lower() != OWN_SCRIPT and base not in names:
                names.append(base)
        f = f.f_back
        n += 1
    return names


def _obj_text(obj):
    if obj is None:
        return '-'
    try:
        info = getattr(obj, 'sim_info', None)
        if info is not None:
            return game.sim_name(info)
        return str(obj)[:80]
    except Exception:
        return '?'


def _source(si):
    try:
        src = si.context.source
        return getattr(src, 'name', None) or str(src)
    except Exception:
        return '?'


def si_text(si):
    try:
        name = game.affordance_name(getattr(si, 'affordance', None))
    except Exception:
        name = '?'
    s = '{} -> {} [{}]'.format(name, _obj_text(getattr(si, 'target', None)), _source(si))
    by = getattr(si, BY_ATTR, None)
    if by:
        s += ' by ' + by
    return s


def _sim_name(sim):
    try:
        return game.sim_name(sim.sim_info)
    except Exception:
        return '?'


def _position(sim):
    try:
        p = sim.position
        return '({:.1f},{:.1f}) L{}'.format(float(p.x), float(p.z), getattr(sim, 'level', '?'))
    except Exception:
        return '?'


def _asleep(sim):
    try:
        for si, is_running in game.sim_interactions(sim):
            if is_running and 'sleep' in game.affordance_name(getattr(si, 'affordance', None)).lower():
                return True
    except Exception:
        pass
    return False


def _energy(sim):
    try:
        pct = game.motive_percent(sim.sim_info, 'motive_Energy')
        return '?' if pct is None else '{}%'.format(int(round(pct * 100)))
    except Exception:
        return '?'


def _hygiene(sim):
    """How clean they are, how fast that changes, and which buffs they have when it changes faster than usual."""
    try:
        info = sim.sim_info
        pct = game.motive_percent(info, 'motive_Hygiene')
        if pct is None:
            return ''
        stat = info.commodity_tracker.get_statistic(game._stat_type('motive_Hygiene'))
        span = float(stat.max_value) - float(stat.min_value)
        rate, times = float(stat.get_change_rate()), float(stat.get_decay_rate_modifier())
        out = ' | hygiene: {:.1f}% ({:+.1f}% per hour, decay x{:g})'.format(pct * 100, rate * 6000 / span, times)
        if times > 1 or rate < -1.5 * float(stat.decay_rate):
            out += ' buffs: ' + ', '.join(sorted(game.affordance_name(b.buff_type) for b in info.Buffs))
        return out
    except Exception:
        return ''


def snapshot():
    try:
        import services
        speed = services.game_clock_service().clock_speed
        speed = getattr(speed, 'name', None) or str(speed)
    except Exception:
        speed = '?'
    sims = list(game.instanced_sims())
    add('== snapshot: clock speed {}, {} Sim(s) on the lot =='.format(speed, len(sims)))
    for sim in sims:
        running, queued = [], []
        for si, is_running in game.sim_interactions(sim):
            (running if is_running else queued).append(si_text(si))
        add('  {} @ {} | doing: {} | queued: {}{}'.format(
            _sim_name(sim), _position(sim), '; '.join(running) or '-', '; '.join(queued) or '-', _hygiene(sim)))


def poll():
    now = time.time()
    if now - _state['last_snap'] >= SNAPSHOT_EVERY:
        _state['last_snap'] = now
        try:
            snapshot()
        except Exception:
            game.warn_once('diag_snapshot', 'diagnostics snapshot failed')
    if now - _state['last_write'] >= WRITE_EVERY:
        _state['last_write'] = now
        write()


# ---------------------------------------------------------------- hooks

def _wrap_append(orig):
    def append(self, interaction, *args, **kwargs):
        if not _enabled():
            return orig(self, interaction, *args, **kwargs)
        try:
            mods = callers()
            if mods:
                setattr(interaction, BY_ATTR, ' < '.join(mods))
        except Exception:
            pass
        result = orig(self, interaction, *args, **kwargs)
        try:
            add('{} {}: {}'.format('queued' if result else 'queue refused', _sim_name(self.sim), si_text(interaction)))
        except Exception:
            pass
        return result
    append._simkit_diag = True
    return append


def _wrap_cancel(orig):
    def cancel(self, *args, **kwargs):
        if _enabled():
            try:
                reason = kwargs.get('cancel_reason_msg')
                if reason is None and len(args) > 1:
                    reason = args[1]
                mods = callers()
                sim = getattr(self, 'sim', None)
                extra = ''
                if 'exit naturally' in str(reason).lower() and \
                        'sleep' in game.affordance_name(getattr(self, 'affordance', None)).lower():
                    extra = ' energy=' + _energy(sim)
                add('cancel {}: {} reason="{}"{}{}'.format(
                    _sim_name(sim), si_text(self), reason, extra,
                    ' by ' + ' < '.join(mods) if mods else ''))
            except Exception:
                pass
        return orig(self, *args, **kwargs)
    cancel._simkit_diag = True
    return cancel


def _wrap_broadcast(orig):
    def apply_broadcaster_effect(self, affected_object, *args, **kwargs):
        if _enabled():
            try:
                if getattr(affected_object, 'is_sim', False) and _asleep(affected_object):
                    obj = getattr(self, 'broadcasting_object', None)
                    key = (getattr(affected_object, 'sim_id', None), type(self).__name__, getattr(obj, 'id', None))
                    now = time.time()
                    if now - _seen_broadcasts.get(key, 0) >= BROADCAST_REPEAT:
                        if len(_seen_broadcasts) > 2000:
                            _seen_broadcasts.clear()
                        _seen_broadcasts[key] = now
                        si = getattr(self, 'interaction', None)
                        effects = ', '.join(type(e).__name__ for e in (getattr(self, 'effects', None) or ()))
                        add('reaches sleeping {}: {} from {}{} effects: {}'.format(
                            _sim_name(affected_object), type(self).__name__, _obj_text(obj),
                            ' ({}: {})'.format(_sim_name(getattr(si, 'sim', None)), si_text(si)) if si is not None else '',
                            effects or '-'))
            except Exception:
                pass
        return orig(self, affected_object, *args, **kwargs)
    apply_broadcaster_effect._simkit_diag = True
    return apply_broadcaster_effect


def _wrap_add_buff(orig):
    def add_buff(self, buff_type, *args, **kwargs):
        if _enabled():
            try:
                info = getattr(self, 'owner', None)
                sim = info.get_sim_instance() if info is not None and hasattr(info, 'get_sim_instance') else None
                if sim is not None and _asleep(sim):
                    src = kwargs.get('buff_source')
                    add('buff on sleeping {}: {}{}'.format(
                        _sim_name(sim), getattr(buff_type, '__name__', str(buff_type)),
                        ' from ' + (si_text(src) if hasattr(src, 'affordance') else str(src)[:120]) if src is not None else ''))
            except Exception:
                pass
        return orig(self, buff_type, *args, **kwargs)
    add_buff._simkit_diag = True
    return add_buff


def _wrap_error_callback(prev):
    def on_error(message, *args, **kwargs):
        if _enabled():
            try:
                add('GAME ERROR: {}'.format(message))
            except Exception:
                pass
        if prev is not None:
            return prev(message, *args, **kwargs)
    on_error._simkit_diag = True
    return on_error


def _wrap_prod_log(orig):
    def prod_log(self, message, *args, **kwargs):
        if _enabled():
            try:
                text = message.format(*args) if args else message
                add('GAME LOG [{}]: {}'.format(getattr(self, 'group', '?'), text))
            except Exception:
                pass
        return orig(self, message, *args, **kwargs)
    prod_log._simkit_diag = True
    return prod_log


def _patch(owner, attr, wrapper):
    orig = getattr(owner, attr, None)
    if orig is None or getattr(orig, '_simkit_diag', False):
        return
    setattr(owner, attr, wrapper(orig))


def install():
    if _state['installed']:
        return
    _state['installed'] = True
    try:
        from interactions.interaction_queue import InteractionQueue
        _patch(InteractionQueue, 'append', _wrap_append)
    except Exception:
        log.error('[diagnostics] could not watch the interaction queue')
    try:
        from interactions.base.super_interaction import SuperInteraction
        _patch(SuperInteraction, 'cancel', _wrap_cancel)
    except Exception:
        log.error('[diagnostics] could not watch cancels')
    try:
        from broadcasters.broadcaster import Broadcaster
        _patch(Broadcaster, 'apply_broadcaster_effect', _wrap_broadcast)
    except Exception:
        log.error('[diagnostics] could not watch broadcasters')
    try:
        from objects.components.buff_component import BuffComponent
        _patch(BuffComponent, 'add_buff', _wrap_add_buff)
    except Exception:
        log.error('[diagnostics] could not watch buffs')
    try:
        import sims4.log
        prev = getattr(sims4.log, 'callback_on_error_or_exception', None)
        if not getattr(prev, '_simkit_diag', False):
            sims4.log.callback_on_error_or_exception = _wrap_error_callback(prev)
        if hasattr(sims4.log, 'ProductionLogger'):
            _patch(sims4.log.ProductionLogger, 'log', _wrap_prod_log)
    except Exception:
        log.error('[diagnostics] could not watch game errors')
    log.info('[diagnostics] recording the last {} minutes to {}'.format(KEEP_SECONDS // 60, FILE_NAME))
