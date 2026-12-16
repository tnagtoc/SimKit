"""Mirror third-party Mod settings dialogs into SimKit_Panel.

Universal (no mod names, no language assumptions):
- A "proxy session" is opened only when the user clicks a menu entry of an imported Mod in SimKit_Panel.
- While the session is active, every regular (non-notification, non-phone) dialog the game is about to show
  is NOT sent to the game client. Instead its title / text / buttons / picker rows / text inputs are serialized
  as localized-string hashes + tokens into SimKit_dialog.json, and SimKit_Panel renders them.
- The user's answer from the panel is handed back to the very same dialog object (on_text_input / pick_results /
  respond), so the original Mod's own callback runs and saves the setting exactly as in-game.
- Outside a session nothing is intercepted.
"""
import json
import os
import time

from simkit_core import log, paths

NO_DIALOG_WAIT = 6.0      # seconds to wait for a dialog after invoking a menu entry
NEXT_DIALOG_WAIT = 4.0    # seconds to wait for a follow-up (sub-menu) dialog after a response
IDLE_TIMEOUT = 15 * 60.0  # abandon a dialog the user never answered

_installed = False
_session = None
_seq = 0


# ----------------------------------------------------------------------------- serialization helpers

def _pb_fields(msg):
    try:
        return {fd.name: v for fd, v in msg.ListFields()}
    except Exception:
        return {}


def loc_to_dict(obj, depth=0):
    """Serialize a LocalizedString (protobuf), a string factory or a plain str into {'h': hash, 't': tokens}."""
    if obj is None or depth > 6:
        return None
    if isinstance(obj, str):
        return {'h': 0, 't': [{'ty': 3, 'raw': obj}]} if obj else None
    if not hasattr(obj, 'hash') and callable(obj):
        try:
            obj = obj()
        except Exception:
            return None
        if obj is None:
            return None
        if isinstance(obj, str):
            return loc_to_dict(obj, depth + 1)
    h = getattr(obj, 'hash', None)
    if h is None:
        return None
    try:
        out = {'h': int(h) & 0xFFFFFFFF, 't': []}
    except Exception:
        return None
    try:
        tokens = list(getattr(obj, 'tokens', ()) or ())
    except Exception:
        tokens = []
    for tok in tokens:
        f = _pb_fields(tok)
        t = {'ty': int(f.get('type', 0) or 0)}
        if f.get('raw_text'):
            t['raw'] = str(f['raw_text'])
        if 'number' in f:
            try:
                t['num'] = float(f['number'])
            except Exception:
                pass
        if 'text_string' in f:
            sub = loc_to_dict(f['text_string'], depth + 1)
            if sub is not None:
                t['sub'] = sub
        fn = f.get('first_name') or ''
        ln = f.get('last_name') or ''
        if fn or ln:
            t['fn'] = str(fn)
            t['ln'] = str(ln)
        if 'is_female' in f:
            t['fem'] = bool(f['is_female'])
        out['t'].append(t)
    if out['h'] == 0 and not out['t']:
        return None
    return out


def _button_types():
    try:
        from ui.ui_dialog import ButtonType
        return ButtonType
    except Exception:
        return None


def _btn_value(name, default):
    bt = _button_types()
    v = getattr(bt, name, None) if bt is not None else None
    try:
        return int(v) if v is not None else default
    except Exception:
        return default


def ok_id():
    return _btn_value('DIALOG_RESPONSE_OK', 1)


def cancel_id():
    return _btn_value('DIALOG_RESPONSE_CANCEL', 2)


def closed_id():
    return _btn_value('DIALOG_RESPONSE_CLOSED', -1)


def _role_of(choice_id):
    try:
        cid = int(choice_id)
    except Exception:
        return 'other'
    if cid == ok_id():
        return 'ok'
    if cid == cancel_id():
        return 'cancel'
    if cid == closed_id():
        return 'close'
    return 'other'


def is_notification(dialog):
    try:
        for base in type(dialog).__mro__:
            if 'Notification' in (getattr(base, '__name__', '') or ''):
                return True
    except Exception:
        pass
    return False


def _sim_name_for_row(row):
    sid = getattr(row, 'sim_id', None)
    if not sid:
        return None
    try:
        import services
        info = services.sim_info_manager().get(sid)
        if info is not None:
            return '{} {}'.format(info.first_name, info.last_name).strip()
    except Exception:
        pass
    return None


def _row_attr(row, *names):
    for n in names:
        try:
            v = getattr(row, n)
        except Exception:
            continue
        if v is not None:
            return v
    return None


def _max_selectable(dialog, picker_fields):
    ms = getattr(dialog, 'max_selectable', None)
    val = None
    if isinstance(ms, int) and not isinstance(ms, bool):
        val = ms
    elif ms is not None:
        for attr in ('number_selectable', 'max_selectable'):
            v = getattr(ms, attr, None)
            if isinstance(v, int):
                val = v
                break
        if val is None:
            fn = getattr(ms, 'get_max_selectable', None)
            if callable(fn):
                try:
                    val = int(fn(dialog))
                except Exception:
                    try:
                        val = int(fn())
                    except Exception:
                        val = None
    if val is None and 'max_selectable' in picker_fields:
        try:
            val = int(picker_fields['max_selectable'])
        except Exception:
            val = None
    if val is None and getattr(dialog, 'multi_select', False):
        val = 0
    return 1 if val is None else val


def serialize_dialog(dialog, build_kwargs=None):
    """Turn any UiDialog / UiPicker / UiDialogTextInput into a JSON-friendly dict."""
    msg = None
    try:
        msg = dialog.build_msg(**(build_kwargs or {}))
    except Exception:
        try:
            msg = dialog.build_msg()
        except Exception:
            msg = None
    mf = _pb_fields(msg) if msg is not None else {}

    out = {
        'class': type(dialog).__name__,
        'title': loc_to_dict(mf.get('title')),
        'text': loc_to_dict(mf.get('text')),
        'buttons': [],
        'inputs': [],
        'rows': [],
        'kind': 'message',
        'min_select': 1,
        'max_select': 1,
    }

    for r in mf.get('choice_responses', []) or []:
        rf = _pb_fields(r)
        if 'choice_id' not in rf:
            continue
        cid = int(rf['choice_id'])
        out['buttons'].append({'id': cid, 'role': _role_of(cid), 'text': loc_to_dict(rf.get('text'))})
    if not out['buttons']:
        if hasattr(dialog, 'text_ok'):
            out['buttons'].append({'id': ok_id(), 'role': 'ok', 'text': None})
        if hasattr(dialog, 'text_cancel'):
            out['buttons'].append({'id': cancel_id(), 'role': 'cancel', 'text': None})

    for ti in mf.get('text_input', []) or []:
        f = _pb_fields(ti)
        name = f.get('text_input_name') or f.get('name') or ''
        item = {
            'name': str(name),
            'title': loc_to_dict(f.get('title')),
            'default': loc_to_dict(f.get('default_text')),
            'initial': loc_to_dict(f.get('initial_value')),
        }
        for k in ('max_length', 'min_length', 'max_value', 'min_value'):
            if k in f:
                try:
                    item[k] = float(f[k])
                except Exception:
                    pass
        rc = f.get('restricted_characters')
        if rc:
            item['restricted'] = str(rc)
        out['inputs'].append(item)
    if not out['inputs']:
        tis = getattr(dialog, 'text_inputs', None)
        try:
            names = list(tis.keys()) if hasattr(tis, 'keys') else list(tis or ())
        except Exception:
            names = []
        for n in names:
            if isinstance(n, str):
                out['inputs'].append({'name': n, 'title': None, 'default': None, 'initial': None})

    rows = getattr(dialog, 'picker_rows', None)
    if rows is not None:
        pf = _pb_fields(mf.get('picker_data')) if 'picker_data' in mf else {}
        out['kind'] = 'picker'
        out['max_select'] = _max_selectable(dialog, pf)
        try:
            out['min_select'] = int(getattr(dialog, 'min_selectable', None) or pf.get('min_selectable', 1) or 1)
        except Exception:
            out['min_select'] = 1
        for idx, row in enumerate(list(rows)):
            name = loc_to_dict(_row_attr(row, 'name', '_name'))
            if name is None:
                sname = _sim_name_for_row(row)
                if sname:
                    name = loc_to_dict(sname)
            out['rows'].append({
                'index': idx,
                'name': name,
                'desc': loc_to_dict(_row_attr(row, 'row_description', '_row_description', 'description')),
                'selected': bool(_row_attr(row, 'is_selected', '_is_selected') or False),
                'enabled': _row_attr(row, 'is_enable', '_is_enable') is not False,
                'is_sim': bool(getattr(row, 'sim_id', None)),
            })
    elif out['inputs']:
        out['kind'] = 'text_input'
    elif len(out['buttons']) > 1 or any(b['role'] == 'other' for b in out['buttons']):
        out['kind'] = 'choice'
    return out


# ----------------------------------------------------------------------------- session state

def session_active():
    return _session is not None


def _write():
    s = _session
    payload = {'updated_at': time.time()}
    if s is None:
        payload['state'] = 'idle'
    else:
        payload.update({
            'session_id': s['id'],
            'guid64': s.get('guid64'),
            'state': s['state'],
            'message': s.get('message', ''),
            'seq': s.get('seq', 0),
            'depth': s.get('depth', 0),
            'dialog': s.get('dialog_data'),
            'notes': s.get('notes', [])[-5:],
        })
    try:
        p = paths.dialog_path()
        tmp = p + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False)
        os.replace(tmp, p)
    except Exception:
        log.error('[dialog_mirror] could not write SimKit_dialog.json')


def begin_session(session_id, guid64=None):
    """Open a proxy session BEFORE invoking the Mod's menu entry (immediate interactions show dialogs synchronously)."""
    global _session
    if _session is not None:
        _release_pending('superseded')
    now = time.monotonic()
    _session = {
        'id': str(session_id),
        'guid64': guid64,
        'state': 'waiting',
        'message': '',
        'seq': 0,
        'depth': 0,
        'dialog': None,
        'dialog_data': None,
        'notes': [],
        'deadline': now + NO_DIALOG_WAIT,
        'last_activity': now,
        'answered_any': False,
    }
    _write()
    return _session


def finish_session(state, message=''):
    """Terminal state: kept on disk for the panel to read, interception stops."""
    global _session
    s = _session
    if s is None:
        return
    s['state'] = state
    s['message'] = message
    s['dialog'] = None
    s['dialog_data'] = None
    _write()
    _session = None


def _release_pending(reason):
    s = _session
    if s is None or s.get('dialog') is None:
        return
    dlg = s['dialog']
    s['dialog'] = None
    s['dialog_data'] = None
    try:
        dlg.respond(cancel_id())
    except Exception:
        pass
    log.info('[dialog_mirror] released pending dialog ({})'.format(reason))


def capture(dialog, build_kwargs=None):
    """Called from the dialog_show hook. Returns True if the dialog was taken over by SimKit."""
    global _seq
    s = _session
    if s is None:
        return False
    if is_notification(dialog):
        try:
            data = serialize_dialog(dialog, build_kwargs)
            note = data.get('text') or data.get('title')
            if note:
                s['notes'].append(note)
                _write()
        except Exception:
            pass
        return False
    try:
        data = serialize_dialog(dialog, build_kwargs)
    except Exception:
        log.error('[dialog_mirror] could not serialize dialog {}'.format(type(dialog).__name__))
        return False
    if s.get('dialog') is not None:
        # A Mod opened a second dialog without the first being answered: keep the newest (it is what the player would see on top).
        s['dialog'] = None
    _seq += 1
    s['seq'] = _seq
    s['dialog'] = dialog
    s['dialog_data'] = data
    s['state'] = 'dialog'
    s['message'] = ''
    s['last_activity'] = time.monotonic()
    s['deadline'] = None
    _write()
    log.info('[dialog_mirror] mirrored {} (seq {})'.format(type(dialog).__name__, _seq))
    return True


def respond(session_id, seq, button=None, picks=None, inputs=None):
    """Hand the panel's answer back to the original dialog object so the Mod's own callback runs."""
    s = _session
    if s is None or str(session_id) != s['id']:
        return False
    if int(seq or 0) != s.get('seq') or s.get('dialog') is None:
        return False
    dialog = s['dialog']
    data = s.get('dialog_data') or {}

    if inputs:
        for name, value in inputs.items():
            done = False
            fn = getattr(dialog, 'on_text_input', None)
            if callable(fn):
                try:
                    fn(name, value)
                    done = True
                except TypeError:
                    try:
                        fn(text_input_name=name, text_input=value)
                        done = True
                    except Exception:
                        pass
                except Exception:
                    pass
            if not done:
                try:
                    resp = getattr(dialog, 'text_input_responses', None)
                    if resp is None:
                        resp = {}
                        dialog.text_input_responses = resp
                    resp[name] = value
                except Exception:
                    pass

    resp_id = button
    if picks is not None and hasattr(dialog, 'picker_rows'):
        rows = list(getattr(dialog, 'picker_rows', None) or [])
        ids = []
        for i in picks:
            try:
                i = int(i)
            except Exception:
                continue
            if 0 <= i < len(rows):
                oid = getattr(rows[i], 'option_id', None)
                ids.append(oid if oid is not None else i)
        fn = getattr(dialog, 'pick_results', None)
        if callable(fn):
            try:
                fn(picked_results=ids)
            except TypeError:
                try:
                    fn(ids)
                except Exception:
                    log.error('[dialog_mirror] pick_results failed')
            except Exception:
                log.error('[dialog_mirror] pick_results failed')
        else:
            try:
                dialog.picked_results = ids
            except Exception:
                pass
        if resp_id is None:
            resp_id = ok_id()
    if resp_id is None:
        btns = data.get('buttons') or []
        resp_id = btns[0]['id'] if btns else ok_id()

    now = time.monotonic()
    s['dialog'] = None
    s['dialog_data'] = None
    s['state'] = 'waiting'
    s['answered_any'] = True
    s['depth'] = s.get('depth', 0) + 1
    s['deadline'] = now + NEXT_DIALOG_WAIT
    s['last_activity'] = now
    _write()
    try:
        dialog.respond(int(resp_id))
    except Exception:
        log.error('[dialog_mirror] Mod callback raised while handling response')
        if _session is s:
            finish_session('error', 'mod_callback_failed')
        return False
    _forget_from_service(dialog)
    return True


def close(session_id):
    s = _session
    if s is None or (session_id and str(session_id) != s['id']):
        return False
    dlg = s.get('dialog')
    s['dialog'] = None
    s['dialog_data'] = None
    if dlg is not None:
        try:
            dlg.respond(cancel_id())
        except Exception:
            pass
        _forget_from_service(dlg)
    # Cancelling may open the parent menu again inside the same session; if so keep mirroring it.
    if _session is s and s.get('dialog') is None:
        finish_session('closed', 'user_closed')
    return True


def _forget_from_service(dialog):
    try:
        import services
        svc = services.ui_dialog_service()
        active = getattr(svc, '_active_dialogs', None)
        did = getattr(dialog, 'dialog_id', None)
        if isinstance(active, dict) and did in active and active[did] is dialog:
            del active[did]
    except Exception:
        pass


def tick():
    """Timeout handling (called every frame, works while paused)."""
    s = _session
    if s is None:
        return
    now = time.monotonic()
    if s['state'] == 'waiting' and s.get('deadline') is not None and now >= s['deadline']:
        if s.get('answered_any'):
            finish_session('done', 'applied')
        else:
            finish_session('no_dialog', 'executed_without_dialog')
        return
    if s['state'] == 'dialog' and now - s.get('last_activity', now) > IDLE_TIMEOUT:
        _release_pending('idle timeout')
        finish_session('closed', 'idle_timeout')


# ----------------------------------------------------------------------------- hook

def _ring_is_none(phone_ring_type):
    if phone_ring_type is None:
        return True
    try:
        from ui.ui_dialog import PhoneRingType
        return phone_ring_type == PhoneRingType.NO_RING
    except Exception:
        try:
            return int(phone_ring_type) == 0
        except Exception:
            return True


_SERVICE_ONLY_KWARGS = ('auto_response', 'caller_id', 'phone_ring_type')


def _build_kwargs(kwargs):
    return {k: v for k, v in (kwargs or {}).items() if k not in _SERVICE_ONLY_KWARGS}


def install():
    """Wrap UiDialogService.dialog_show (single choke point for every dialog type)."""
    global _installed
    if _installed:
        return True
    try:
        from ui.ui_dialog_service import UiDialogService
        original = UiDialogService.dialog_show

        def dialog_show(self, dialog, *args, **kwargs):
            if _session is not None:
                ring = args[0] if args else kwargs.get('phone_ring_type')
                try:
                    if _ring_is_none(ring) and capture(dialog, _build_kwargs(kwargs)):
                        return None
                except Exception:
                    log.error('[dialog_mirror] capture failed')
            return original(self, dialog, *args, **kwargs)

        UiDialogService.dialog_show = dialog_show
        _installed = True
        log.info('[dialog_mirror] hooked UiDialogService.dialog_show')
        return True
    except Exception:
        pass
    try:
        from ui.ui_dialog import UiDialogBase
        original_show = UiDialogBase.show_dialog

        def show_dialog(self, on_response=None, **kwargs):
            if _session is not None and not is_notification(self):
                try:
                    if on_response is not None:
                        self.add_listener(on_response)
                    if capture(self, _build_kwargs(kwargs)):
                        return None
                    if on_response is not None:
                        # not captured: avoid adding the listener twice
                        return original_show(self, **kwargs)
                except Exception:
                    log.error('[dialog_mirror] capture failed')
            return original_show(self, on_response=on_response, **kwargs)

        UiDialogBase.show_dialog = show_dialog
        _installed = True
        log.info('[dialog_mirror] hooked UiDialogBase.show_dialog (fallback)')
        return True
    except Exception:
        log.error('[dialog_mirror] could not hook dialogs')
    return False
