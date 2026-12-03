"""Two small AI-workspace surfaces that do not belong to the conversation core.

* ``/api/ai/ws/active-workflow`` — the canvas the browser has open, so server-side tools and an MCP
  client answer "what is open" from a fact (``services/active_workflow.py``).
* ``/api/ai/ws/providers/<id>/usage`` — the provider's own usage meters (OpenCode Go publishes
  rolling/weekly/monthly); ``supported: false`` is a fact, not an error, so the panel hides the
  block instead of showing a zero that would read as "nothing used".

They live beside, not inside, ``api/ai_workspace.py``: that module is size-frozen, and these routes
have no conversation state to share with it.
"""

from __future__ import annotations

from flask import Blueprint, abort, jsonify, request


def create_blueprint():
    blueprint = Blueprint('ai_surface', __name__, url_prefix='/api/ai/ws')

    def body() -> dict:
        payload = request.get_json(silent=True)
        if payload is None:
            if (request.get_data(cache=True) or b'').strip():
                abort(400, description='a JSON object body is required')
            return {}
        if not isinstance(payload, dict):
            abort(400, description='a JSON object body is required')
        return payload

    def provider_key() -> str:
        return str(request.headers.get('X-Provider-Key') or body().get('api_key') or '')

    def _refusal(exc) -> tuple:
        payload = exc.as_dict() if hasattr(exc, 'as_dict') else {'ok': False, 'error': str(exc)}
        payload['ok'] = False
        return jsonify(payload), 400

    @blueprint.get('/active-workflow')
    def active_workflow():
        from services import active_workflow as canvas

        return jsonify({'ok': True, 'active': canvas.read()})

    @blueprint.post('/active-workflow')
    def report_active_workflow():
        from services import active_workflow as canvas

        return jsonify({'ok': True, 'active': canvas.save(body())})

    @blueprint.get('/providers/<provider_id>/usage')
    def provider_usage(provider_id):
        from ai.errors import AIError as ProductAIError
        from ai.providers.registry import get_provider

        try:
            provider = get_provider(provider_id)
        except ProductAIError as exc:
            return _refusal(exc)
        method = getattr(provider, 'usage', None)
        if method is None:
            return jsonify({'ok': True, 'supported': False, 'provider': provider_id})
        try:
            answer = method(provider_key())
        except ProductAIError as exc:
            return _refusal(exc)
        if answer is None:
            return jsonify({'ok': True, 'supported': False, 'provider': provider_id})
        return jsonify(answer)

    return blueprint
