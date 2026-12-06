"""The AI browser's HTTP edge: one screenshot, served to the account that took it.

The panel draws a shot with a plain ``<img src>``, so the bytes need a route of their own. It lives
here rather than inside the workspace blueprint because it is not the conversation surface: a shot
outlives the turn that took it (a reloaded answer re-renders the same ``<img>``), it answers an image
rather than JSON, and it is the only read the browser surface needs from the page.

The id is shape-checked by the store, so a traversal never becomes a path — the route is a second
door to the same directory, not a second rule about what may be in it.
"""

from __future__ import annotations

from ai.errors import AIError as HostError
from flask import Blueprint, send_file
from runtime import account_context

from services.browser.errors import BrowserError


def create_blueprint():
    blueprint = Blueprint('ai_browser', __name__, url_prefix='/api/ai/ws/browser')

    def account() -> str:
        current = account_context.current()
        return str(current.user_id) if current is not None else 'default'

    @blueprint.get('/shots/<shot_id>')
    def shot(shot_id):
        from services.browser import shots

        try:
            path = shots.path_for(account(), shot_id)
        except BrowserError as exc:
            refusal = HostError(exc.key, kind=exc.kind, **exc.params).as_dict()
            refusal['ok'] = False
            return refusal, 404
        return send_file(path, mimetype='image/png', max_age=0)

    return blueprint
