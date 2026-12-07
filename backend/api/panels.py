"""The panel host surface: one boot map, one layout patch, one action door, one change stream.

No route here knows a panel. A click becomes an operation call, the map is regenerated from the
declarations, and a layout change is the account's own small file.
"""

from __future__ import annotations

import json
import queue

from capabilities_kernel import panel
from flask import Blueprint, Response, jsonify, request
from panel_host import access, catalog, dispatch, events, layout

bp = Blueprint('panels', __name__, url_prefix='/api/panels')


def _account() -> str:
    from runtime import account_context

    current = account_context.current()
    return str(current.user_id) if current is not None else 'default'


def _host() -> str:
    value = str(request.args.get('host') or 'island').strip()
    if value == 'all':
        return ''
    if value not in panel.HOST_REGIONS:
        raise ValueError(f'unknown host: {value}')
    return value


def _boot(host: str = ''):
    payload = catalog.boot(_account(), host, access.environment())
    response = jsonify(payload)
    response.set_etag(payload['rev'])
    # The shim is a pointer, not content: a rebuilt map must be seen on the next request.
    response.headers['Cache-Control'] = 'no-cache'
    return response


@bp.get('/', strict_slashes=False)
def boot():
    try:
        host = _host()
    except ValueError as exc:
        return jsonify({'ok': False, 'error': str(exc), 'key': 'panel.host'}), 400
    payload = catalog.boot(_account(), host, access.environment())
    if request.headers.get('If-None-Match') == f'"{payload["rev"]}"':
        return Response(status=304)
    response = jsonify(payload)
    response.set_etag(payload['rev'])
    response.headers['Cache-Control'] = 'no-cache'
    return response


@bp.patch('/layout')
def patch_layout():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'ok': False, 'error': 'a JSON object body is required', 'key': 'panel.layout'}), 400
    try:
        layout.update(_account(), payload)
    except ValueError as exc:
        return jsonify({'ok': False, 'error': str(exc), 'key': 'panel.layout'}), 400
    return _boot('island')


@bp.post('/<panel_id>/call')
def call(panel_id):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({'ok': False, 'error': 'a JSON object body is required', 'key': 'panel.arguments'}), 400
    try:
        result = dispatch.call(
            _account(),
            panel_id,
            str(payload.get('operation') or ''),
            payload.get('args') or {},
            bool(payload.get('confirm')),
        )
    except dispatch.PanelRefusalError as exc:
        return (
            jsonify({'ok': False, 'error': exc.code, 'key': exc.code, 'detail': exc.detail}),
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
