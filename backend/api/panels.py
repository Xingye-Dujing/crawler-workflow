"""The panel host surface: one boot map, one layout patch, one action door, one change stream.

No route here knows a panel. A click becomes an operation call, the map is regenerated from the
declarations, and a layout change is the account's own small file.
"""

from __future__ import annotations

import json
import queue

from capabilities_kernel import panel
from flask import Blueprint, Response, abort, jsonify, request, send_file
from panel_host import access, catalog, dispatch, events, layout

from api.http import _bad_body, _json_body
from i18n import t

bp = Blueprint('panels', __name__, url_prefix='/api/panels')


def _account() -> str:
    from runtime import account_context

    current = account_context.current()
    return str(current.user_id) if current is not None else 'default'


def _boot(host: str = ''):
    payload = catalog.boot(_account(), host, access.environment())
    response = jsonify(payload)
    response.set_etag(payload['rev'])
    # The shim is a pointer, not content: a rebuilt map must be seen on the next request.
    response.headers['Cache-Control'] = 'no-cache'
    return response


@bp.get('/', strict_slashes=False)
def boot():
    # ``all`` is the every-host view; catalog.boot translates it (the panel.list operation asks the
    # same function), so this route only validates the name.
    host = str(request.args.get('host') or 'island').strip()
    if host != 'all' and host not in panel.HOST_REGIONS:
        return jsonify({'ok': False, 'error': t('panel.host', detail=host), 'key': 'panel.host'}), 400
    payload = catalog.boot(_account(), host, access.environment())
    if request.headers.get('If-None-Match') == f'"{payload["rev"]}"':
        return Response(status=304)
    response = jsonify(payload)
    response.set_etag(payload['rev'])
    response.headers['Cache-Control'] = 'no-cache'
    return response


@bp.patch('/layout')
def patch_layout():
    payload = _json_body()
    if payload is None:
        return _bad_body()
    try:
        layout.update(_account(), payload)
    except ValueError as exc:
        return jsonify({'ok': False, 'error': t('panel.layout', detail=str(exc)), 'key': 'panel.layout'}), 400
    except OSError as exc:
        # A storage failure answers in the envelope the panel parses, never an HTML 500.
        return (
            jsonify(
                {'ok': False, 'error': t('panel.layoutUnwritable', detail=str(exc)), 'key': 'panel.layoutUnwritable'}
            ),
            500,
        )
    return _boot('island')


@bp.post('/<panel_id>/call')
def call(panel_id):
    payload = _json_body()
    if payload is None:
        return _bad_body()
    try:
        result = dispatch.call(
            _account(),
            panel_id,
            str(payload.get('operation') or ''),
            payload.get('args') or {},
            bool(payload.get('confirm')),
        )
    except dispatch.PanelRefusalError as exc:
        # A reader needs the sentence, not the key; the key stays for a program that branches on it.
        sentence = t(exc.code, detail=exc.detail, panel=exc.detail)
        return (
            jsonify({'ok': False, 'error': sentence, 'key': exc.code, 'detail': exc.detail}),
            exc.status,
        )
    return jsonify({'ok': True, 'result': result})


@bp.get('/events')
def stream():
    client = events.subscribe()

    def generate():
        try:
            yield 'retry: 5000\n\n'
            while True:
                try:
                    row = client.get(timeout=25)
                except queue.Empty:
                    yield ': keep-alive\n\n'
                    continue
                yield f'data: {json.dumps(row, ensure_ascii=False)}\n\n'
        finally:
            events.unsubscribe(client)

    return Response(
        generate(),
        mimetype='text/event-stream',
        headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'},
    )


@bp.get('/profiles')
def profiles_catalog():
    from panel_host import profiles

    return jsonify({'ok': True, 'profiles': profiles.public(), 'default': profiles.DEFAULT})


@bp.get('/<panel_id>/client.js')
def client_js(panel_id):
    """A local panel's browser half. Code, so local/admin only; a cloud host answers 404."""
    from core.config import Config
    from runtime import policy

    if Config.CLOUD_MODE or not policy.may_administer_machine():
        abort(404)
    target = catalog.client_file(_account(), panel_id)
    if not target:
        abort(404)
    return send_file(target, mimetype='application/javascript', max_age=0)
