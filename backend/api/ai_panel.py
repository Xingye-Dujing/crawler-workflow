"""The assistant-ui island: the preview page plus the two stable routes the classic page mounts.

The bundle lives in ``backend/static/ai2`` (built by ``ai_ui``). ``index.html`` is the standalone
``/ai2`` preview; the product page loads the same bundle through ``/assistant/island.js`` and
``/assistant/island.css``, whose names come from the build manifest so a rebuild never leaves a stale
hash in ``index.html``.
"""

from __future__ import annotations

import json
import os

from flask import Blueprint, Response, abort, current_app, redirect, request, send_from_directory

bp = Blueprint('ai_panel', __name__)

ASSET_DIR = 'ai2'


def _manifest() -> dict:
    root = os.path.join(current_app.static_folder, ASSET_DIR)
    try:
        with open(os.path.join(root, 'build.json'), encoding='utf-8') as handle:
            return json.load(handle)
    except (OSError, ValueError):
        abort(404)


def _asset(kind: str):
    root = os.path.join(current_app.static_folder, ASSET_DIR)
    manifest = _manifest()
    name = str(manifest.get(kind) or '')
    # The manifest is written by our own build; still refuse anything that is not a plain asset.
    if not name.startswith('assets/') or '..' in name:
        abort(404)
    return send_from_directory(root, name)


@bp.get('/ai2')
def preview_root():
    """The built page uses relative asset URLs; without the trailing slash they resolve at `/assets`."""
    target = (request.script_root or '') + '/ai2/'
    if request.query_string:
        target += '?' + request.query_string.decode()
    return redirect(target, code=308)


@bp.get('/ai2/')
def preview():
    return send_from_directory(os.path.join(current_app.static_folder, ASSET_DIR), 'index.html')


@bp.get('/assistant/island.js')
def island_js():
    """The stable URL, as a one-line module that imports the hashed entry by a relative path.

    The bundle is split into chunks, and the entry imports them with paths relative to ITS OWN url
    (``./npm-react-<hash>.js``). Served from ``/assistant/island.js`` those would resolve under
    ``/assistant/`` and 404. The shim keeps the entry at ``../ai2/assets/``, where they resolve, and
    the classic page still has one stable URL to mount. The relative form also survives the
    ``/crawler`` reverse proxy: ``/crawler/assistant/island.js`` points at ``/crawler/ai2/assets/``,
    which the proxy strips back to this app.

    The shim is a POINTER to the build, so it must not be cached: after a rebuild the old copy
    imported a deleted hash and the panel mounted nowhere (an empty ``#ai-root``) until the reader
    hard-refreshed. The hashed entry it names is content-addressed and stays cacheable.
    """
    name = str(_manifest().get('entry') or '')
    if not name.startswith('assets/') or '..' in name:
        abort(404)
    # A relative import keeps the subpath deployment working: from /assistant/island.js it names
    # /ai2/<entry>, and from /crawler/assistant/island.js it names /crawler/ai2/<entry>. A root
    # absolute /ai2 would send the /crawler request to a neighbour. The entry's own chunk imports
    # stay relative to its URL, which is why the pointer must land in /ai2/assets/ either way.
    return Response(
        f'import "../ai2/{name}";\n',
        mimetype='application/javascript',
        headers={'Cache-Control': 'no-cache'},
    )


@bp.get('/assistant/island.css')
def island_css():
    return _asset('style')
