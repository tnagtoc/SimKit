"""Universal live in-game third-party Mod menu scanner & invoker for SimKit.

100% portable, language-agnostic, and mod-agnostic:
- Only runs when explicitly triggered by the user clicking Scan in SimKit_Panel while The Sims 4 is in Live Mode.
- Discovers real third-party mod menu/settings interactions currently loaded in memory (using 64-bit custom
  tuning IDs & Mods .ts4script provenance — never hardcoding any mod name or language).
- Exports exact STBL uint32 hashes + pie_menu_category chains to SimKit_mod_menus.json so SimKit_Panel resolves
  them directly from each mod's own .package STBL tables in the game's active language!
- Supports one-click invoking any discovered mod menu interaction back inside The Sims 4.
"""
import inspect
import json
import os
import time

from simkit_core import game, log, paths

CUSTOM_GUID_THRESHOLD = 0x10000000  # EA vanilla tuning IDs are small sequential ints; custom FNV64 hashes are huge

_SIMKIT_MODULES = ('simkit_core', 'simkit_schedules', 'simkit_baby_care', 'simkit_example')
_last_cmd_id = None


def _extract_loc_info(loc_obj):
    """Extract (uint32_hash, raw_text) from a Sims 4 LocalizedString / TunableLocalizedStringFactory."""
    if loc_obj is None:
        return 0, ''
    if isinstance(loc_obj, str):
        return 0, loc_obj.strip()
    try:
        # Direct LocalizedString protobuf / wrapper
        h = getattr(loc_obj, 'hash', None)
        if h is not None:
            hi = int(h) & 0xFFFFFFFF
            if hi != 0:
                return hi, ''
        # TunableLocalizedStringFactory wrapper: inspect _string_id / _raw_string / string_id
        for attr in ('_string_id', 'string_id', '_hash'):
            v = getattr(loc_obj, attr, None)
            if v is not None:
                vi = int(v) & 0xFFFFFFFF
                if vi != 0:
                    return vi, ''
        for attr in ('_raw_string', 'raw_string'):
            v = getattr(loc_obj, attr, None)
            if isinstance(v, str) and v.strip():
                return 0, v.strip()
        # Try calling zero-arg factory safely (TunableLocalizedStringFactory returns LocalizedString proto)
        if callable(loc_obj):
            built = loc_obj()
            if built is not None and built is not loc_obj:
                return _extract_loc_info(built)
    except Exception:
        pass
    return 0, ''


def _script_file_of_single(cls):
    try:
        mod_name = getattr(cls, '__module__', '') or ''
        if not mod_name or any(mod_name.startswith(p) for p in _SIMKIT_MODULES):
            return ''
        src = inspect.getfile(cls)
        if not src:
            return ''
        low = src.lower()
        idx = low.find('.ts4script')
        if idx >= 0:
            arc = src[:idx + len('.ts4script')]
            return os.path.basename(arc)
    except Exception:
        pass
    return ''


def _script_file_of(cls):
    """Return basename of the .ts4script archive that implements cls (walking the MRO, because XML-tuned
    instances live in 'sims4.tuning.instances' while their behaviour comes from a scripted base class)."""
    try:
        for base in getattr(cls, '__mro__', None) or (cls,):
            sf = _script_file_of_single(base)
            if sf:
                return sf
    except Exception:
        pass
    return ''


_SETTINGS_WORDS = ('setting', 'config', 'option', 'menu', 'preference', 'cheat', 'control')


def _is_settings_like(cls_name):
    """Internal tuning names are not localized, so this is language independent (only used for ordering)."""
    low = (cls_name or '').lower()
    return any(w in low for w in _SETTINGS_WORDS)


def _is_simkit_aff(aff):
    try:
        m = getattr(aff, '__module__', '') or ''
        if any(m.startswith(p) for p in _SIMKIT_MODULES):
            return True
        nm = (getattr(aff, '__name__', '') or '').lower()
        if nm.startswith('simkit') or nm.startswith('simschedules'):
            return True
    except Exception:
        pass
    return False


def _is_immediate_si(aff):
    try:
        for base in getattr(aff, '__mro__', ()) or ():
            bn = getattr(base, '__name__', '') or ''
            if 'ImmediateSuperInteraction' in bn:
                return True
    except Exception:
        pass
    return False


def _is_mixer(aff):
    try:
        for base in getattr(aff, '__mro__', ()) or ():
            bn = getattr(base, '__name__', '') or ''
            if bn == 'MixerInteraction':
                return True
    except Exception:
        pass
    return False


def _cat_chain(aff):
    """Walk pie_menu_category -> parent from root to leaf."""
    chain = []
    seen = set()
    cat = getattr(aff, 'pie_menu_category', None)
    depth = 0
    while cat is not None and id(cat) not in seen and depth < 8:
        seen.add(id(cat))
        depth += 1
        gid = 0
        try:
            gid = int(getattr(cat, 'guid64', 0) or 0)
        except Exception:
            gid = 0
        ch, craw = _extract_loc_info(getattr(cat, '_display_name', None) or getattr(cat, 'display_name', None))
        cname = getattr(cat, '__name__', '') or ''
        chain.append({
            'guid64': gid,
            'hash': ch,
            'raw': craw,
            'name': cname,
        })
        cat = getattr(cat, '_parent', None) or getattr(cat, 'parent', None)
    chain.reverse()
    return chain


def get_game_locale():
    """Detect the active Sims 4 locale string (e.g. 'zh_cn', 'zh_tw', 'en_us', 'ja_jp', 'ko_kr')."""
    try:
        import services
        get_loc = getattr(services, 'get_locale', None)
        if callable(get_loc):
            val = get_loc()
            if val is not None:
                return str(val).lower().replace('-', '_')
    except Exception:
        pass
    try:
        from sims4 import localization
        for attr in ('get_locale', 'LOCALE'):
            v = getattr(localization, attr, None)
            if callable(v):
                v = v()
            if v:
                return str(v).lower().replace('-', '_')
    except Exception:
        pass
    return ''


def _collect_target_sets():
    """Collect affordance IDs present on active Sim, computers, and mailboxes on the current lot."""
    sim_affs = set()
    comp_affs = set()
    mail_affs = set()
    try:
        asim = game.active_sim()
        if asim is not None:
            for aff in game.object_affordances(asim, None):
                gid = int(getattr(aff, 'guid64', 0) or 0)
                if gid:
                    sim_affs.add(gid)
    except Exception:
        pass
    try:
        found_comp = False
        found_mail = False
        for obj in game.lot_objects():
            dname = (getattr(getattr(obj, 'definition', None), 'name', '') or '').lower()
            cname = type(obj).__name__.lower()
            if not found_comp and ('computer' in dname or 'laptop' in dname or 'computer' in cname):
                found_comp = True
                for aff in game.object_affordances(obj, None):
                    gid = int(getattr(aff, 'guid64', 0) or 0)
                    if gid:
                        comp_affs.add(gid)
            elif not found_mail and ('mailbox' in dname or 'mailbox' in cname):
                found_mail = True
                for aff in game.object_affordances(obj, None):
                    gid = int(getattr(aff, 'guid64', 0) or 0)
                    if gid:
                        mail_affs.add(gid)
            if found_comp and found_mail:
                break
    except Exception:
        pass
    return sim_affs, comp_affs, mail_affs


def _lookup_affordance(mgr, guid64):
    aff = None
    try:
        aff = mgr.get(int(guid64))
    except Exception:
        aff = None
    if aff is None:
        try:
            for t in mgr.types.values():
                if int(getattr(t, 'guid64', 0) or 0) == int(guid64):
                    return t
        except Exception:
            pass
    return aff


def _target_candidates(preferred='auto'):
    asim = game.active_sim()
    found = {'sim': asim}
    for kind in ('computer', 'mailbox'):
        try:
            found[kind] = _find_lot_target(kind)
        except Exception:
            found[kind] = None
    order = [preferred] if preferred in found else []
    order += [k for k in ('sim', 'computer', 'mailbox') if k not in order]
    return asim, [(k, found[k]) for k in order if found.get(k) is not None]


def _available_on(aff, asim, targets):
    """Return the target kind on which this interaction currently passes its tests ('' if none, None if unknown)."""
    if asim is None:
        return None
    pot = getattr(aff, 'potential_interactions', None)
    if not callable(pot):
        return None
    try:
        ctx = game.make_context(asim)
    except Exception:
        return None
    for kind, tgt in targets:
        try:
            for aop in pot(tgt, ctx):
                if bool(aop.test(ctx)):
                    return kind
        except Exception:
            continue
    return ''


def check_menus(check_id, guids, preferred=None):
    """Live availability check of menu entries (so the panel only offers entries the game would accept now)."""
    import services
    import sims4.resources

    mgr = services.get_instance_manager(sims4.resources.Types.INTERACTION)
    out = {}
    for g in guids or []:
        try:
            gid = int(g)
        except Exception:
            continue
        aff = _lookup_affordance(mgr, gid) if mgr is not None else None
        if aff is None:
            out[str(gid)] = ''
            continue
        pref = (preferred or {}).get(str(gid), 'auto')
        asim, targets = _target_candidates(pref)
        res = _available_on(aff, asim, targets)
        out[str(gid)] = 'unknown' if res is None else res
    payload = {'id': str(check_id), 'updated_at': time.time(), 'available': out}
    p = paths.menu_state_path()
    tmp = p + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False)
    os.replace(tmp, p)
    return payload


def scan_loaded_mod_menus(scan_id=''):
    """Dynamically scan all loaded third-party mod menus in the live Sims 4 process."""
    import services
    import sims4.resources

    sim_affs, comp_affs, mail_affs = _collect_target_sets()
    try:
        scan_sim, scan_targets = _target_candidates('auto')
    except Exception:
        scan_sim, scan_targets = None, []
    present_kinds = set(k for k, _ in scan_targets)
    have_target_sets = bool(sim_affs or comp_affs or mail_affs)
    mgr = services.get_instance_manager(sims4.resources.Types.INTERACTION)
    all_types = list(mgr.types.values()) if mgr is not None else []

    out = []
    seen_gids = set()

    for aff in all_types:
        try:
            if _is_simkit_aff(aff) or _is_mixer(aff):
                continue
            if getattr(aff, 'debug', False):
                continue
            if getattr(aff, 'allow_user_directed', True) is False:
                continue

            gid = int(getattr(aff, 'guid64', 0) or 0)
            if gid <= 0 or gid in seen_gids:
                continue

            script_file = _script_file_of(aff)
            chain = _cat_chain(aff)
            has_custom_cat = any(c['guid64'] >= CUSTOM_GUID_THRESHOLD for c in chain)
            is_custom = (gid >= CUSTOM_GUID_THRESHOLD) or bool(script_file) or has_custom_cat
            if not is_custom:
                continue

            is_imm = _is_immediate_si(aff)
            # Real settings/menu actions are ImmediateSuperInteractions (never Sim routing/gameplay animations)
            if not is_imm:
                continue

            # Exclude non-menu ambient/autonomous-only interactions without a display name
            nh, nraw = _extract_loc_info(getattr(aff, '_display_name', None) or getattr(aff, 'display_name', None))
            if nh == 0 and not nraw:
                continue

            cls_name = getattr(aff, '__name__', '') or ''
            low_nm = cls_name.lower()
            # Filter out obvious internal/picker-continuation/debug entries that are not top-level menu actions
            if any(bad in low_nm for bad in ('_mixer', 'passive', 'continuation', 'placeholder',
                                             'poseplayer_pose', 'frompicker', '_debug_', 'debug_')):
                continue

            on_menu_target = (gid in sim_affs) or (gid in comp_affs) or (gid in mail_affs)
            if gid in comp_affs and gid not in sim_affs:
                tgt_kind = 'computer'
            elif gid in mail_affs and gid not in sim_affs:
                tgt_kind = 'mailbox'
            elif gid in sim_affs:
                tgt_kind = 'sim'
            elif 'computer' in low_nm:
                tgt_kind = 'computer'
            elif 'mailbox' in low_nm:
                tgt_kind = 'mailbox'
            else:
                tgt_kind = 'auto'

            settings_like = _is_settings_like(cls_name)
            # Drop unattached internal/object/ground interactions when live target sets are available
            if have_target_sets and not on_menu_target:
                missing_lot_obj = (tgt_kind in ('computer', 'mailbox') and tgt_kind not in present_kinds)
                if not (missing_lot_obj and settings_like):
                    continue

            avail = _available_on(aff, scan_sim, scan_targets)
            if avail == '':
                # Explicitly failed aop.test(ctx) on every available target -> conditional/internal action, skip!
                missing_lot_obj = (tgt_kind in ('computer', 'mailbox') and tgt_kind not in present_kinds)
                if not (missing_lot_obj and settings_like):
                    continue
            elif avail:
                tgt_kind = avail

            seen_gids.add(gid)
            out.append({
                'available': 'unknown' if avail is None else avail,
                'settings_like': settings_like,
                'guid64': gid,
                'class_name': cls_name,
                'module': getattr(aff, '__module__', '') or '',
                'script_file': script_file,
                'name_hash': nh,
                'name_raw': nraw,
                'is_immediate': is_imm,
                'target_kind': tgt_kind,
                'cat_chain': chain,
            })
        except Exception:
            continue

    payload = {
        'scan_id': scan_id or str(int(time.time())),
        'scanned_at': int(time.time()),
        'game_locale': get_game_locale(),
        'count': len(out),
        'interactions': out,
    }
    p = paths.mod_menus_path()
    tmp = p + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False)
    os.replace(tmp, p)
    log.info('[mod_bridge] scanned {} custom mod menu interaction(s) (locale={})'.format(len(out), payload['game_locale']))
    return payload


def _find_lot_target(kind):
    for obj in game.lot_objects():
        dname = (getattr(getattr(obj, 'definition', None), 'name', '') or '').lower()
        cname = type(obj).__name__.lower()
        if kind == 'computer' and ('computer' in dname or 'laptop' in dname or 'computer' in cname):
            return obj
        if kind == 'mailbox' and ('mailbox' in dname or 'mailbox' in cname):
            return obj
    return None


def invoke_interaction(guid64, target_kind='auto'):
    """Invoke a discovered third-party mod menu interaction right inside The Sims 4."""
    import services
    import sims4.resources

    asim = game.active_sim()
    if asim is None:
        log.info('[mod_bridge] invoke failed: no active sim')
        return False

    mgr = services.get_instance_manager(sims4.resources.Types.INTERACTION)
    if mgr is None:
        return False

    aff = _lookup_affordance(mgr, guid64)
    if aff is None:
        log.info('[mod_bridge] interaction guid64={} not found'.format(guid64))
        return False

    targets = []
    if target_kind == 'computer':
        comp = _find_lot_target('computer')
        if comp is not None:
            targets.append(comp)
        targets.append(asim)
    elif target_kind == 'mailbox':
        mb = _find_lot_target('mailbox')
        if mb is not None:
            targets.append(mb)
        targets.append(asim)
    elif target_kind == 'sim':
        targets.append(asim)
    else:
        targets.append(asim)
        comp = _find_lot_target('computer')
        if comp is not None:
            targets.append(comp)
        mb = _find_lot_target('mailbox')
        if mb is not None:
            targets.append(mb)

    for tgt in targets:
        if game.push(asim, aff, tgt):
            log.info('[mod_bridge] invoked {} on {}'.format(game.affordance_name(aff), type(tgt).__name__))
            return True
    log.info('[mod_bridge] could not push {} (guid64={})'.format(game.affordance_name(aff), guid64))
    return False


def open_menu(session_id, guid64, target_kind='auto'):
    """Open an imported Mod's menu entry with its dialogs mirrored into SimKit_Panel."""
    from simkit_core import dialog_mirror
    dialog_mirror.install()
    dialog_mirror.begin_session(session_id, guid64)
    ok = False
    try:
        ok = invoke_interaction(guid64, target_kind)
    except Exception:
        log.error('[mod_bridge] open_menu invoke raised')
        ok = False
    if not ok and dialog_mirror.session_active() and dialog_mirror._session.get('dialog') is None:
        dialog_mirror.finish_session('error', 'invoke_failed')
    return ok


_last_fast_poll = 0.0


def poll_fast():
    """Called every Zone.update: while a mirrored dialog session is open, react to panel answers within ~0.1s."""
    global _last_fast_poll
    try:
        from simkit_core import dialog_mirror
    except Exception:
        return
    if not dialog_mirror.session_active():
        return
    now = time.monotonic()
    if now - _last_fast_poll < 0.1:
        return
    _last_fast_poll = now
    poll_commands()
    dialog_mirror.tick()


def poll_commands():
    """Poll SimKit_cmd.json (even while paused) to execute scan/invoke/dialog commands."""
    global _last_cmd_id
    p = paths.cmd_path()
    if not os.path.exists(p):
        return
    try:
        with open(p, 'r', encoding='utf-8') as f:
            cmd = json.load(f)
    except Exception:
        return
    try:
        os.remove(p)
    except Exception:
        pass
    if not isinstance(cmd, dict):
        return
    cid = str(cmd.get('id', ''))
    if cid and cid == _last_cmd_id:
        return
    _last_cmd_id = cid

    action = cmd.get('action', '')
    try:
        if action == 'scan_mods':
            scan_loaded_mod_menus(scan_id=cid)
            try:
                from simkit_core import external_ui
                external_ui.write_live_state(force=True)
            except Exception:
                pass
        elif action == 'invoke_interaction':
            gid = cmd.get('guid64')
            if gid is not None:
                invoke_interaction(gid, cmd.get('target_kind', 'auto'))
        elif action == 'menu_open':
            gid = cmd.get('guid64')
            if gid is not None:
                open_menu(cmd.get('session') or cid, gid, cmd.get('target_kind', 'auto'))
        elif action == 'dialog_respond':
            from simkit_core import dialog_mirror
            dialog_mirror.respond(cmd.get('session'), cmd.get('seq'), cmd.get('button'),
                                  cmd.get('picks'), cmd.get('inputs'))
        elif action == 'dialog_close':
            from simkit_core import dialog_mirror
            dialog_mirror.close(cmd.get('session'))
        elif action == 'check_menus':
            check_menus(cid, cmd.get('guids') or [], cmd.get('preferred') or {})
        try:
            from simkit_core import dialog_mirror
            dialog_mirror.tick()
        except Exception:
            pass
    except Exception:
        log.error('[mod_bridge] command {} failed'.format(action))
