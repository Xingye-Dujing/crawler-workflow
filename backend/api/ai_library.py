"""The Python extension's HTTP routes, registered on the workspace blueprint.

Split out of ``api/ai_workspace.py`` when that module crossed its size budget. The URLs, methods
and answers are unchanged: ``register`` adds the routes to the SAME blueprint, so ``/api/ai/ws``
keeps one prefix and one error envelope.

The helpers it needs from its former module (the account id, the JSON body reader and the three
refusal renderers) arrive as arguments instead of an import: that keeps the dependency one-way
(``ai_workspace`` imports this module, never the reverse).
"""

from __future__ import annotations

from flask import jsonify, request

#: The prefix of the blueprint these routes join (``api.ai_workspace`` owns it). Declared here so a
#: static reader can see the real URL of a route registered from this module; a drift from the
#: owner's prefix fails the body-policy matrix, which compares exact paths.
URL_PREFIX = '/api/ai/ws'


def register(blueprint, *, manager, account, body, machine_refusal, host_refusal, int_arg) -> None:
    """Add the ``/python/*`` routes to *blueprint* (idempotent by the caller's single call)."""

    @blueprint.get('/python/status')
    def python_status():
        from runtime.settings import get_setting

        from services import python_runtime as host_runtime

        report = host_runtime.interpreter(refresh=str(request.args.get('refresh') or '') in ('1', 'true'))
        report = {key: value for key, value in report.items() if key != 'command'}
        plan = host_runtime.install_plan()
        plan.pop('target', None)
        environment = manager.workspace(account()).host.environment().capabilities()
        return jsonify(
            {
                'ok': True,
                'enabled': bool(get_setting('ai_allow_python')),
                'allowed': bool(environment.get('code_plugins')),
                'report': report,
                'install': plan,
            }
        )

    @blueprint.route('/python/scripts', methods=['GET', 'POST'])
    def python_scripts():
        from services import python_scripts as host_scripts

        if request.method == 'POST':
            refusal = machine_refusal()
            if refusal is not None:
                return refusal
            try:
                return jsonify({'ok': True, 'script': host_scripts.save_script(body())})
            except Exception as exc:
                return host_refusal(exc)
        return jsonify({'ok': True, 'scripts': host_scripts.all_scripts()})

    @blueprint.get('/python/scripts/<script_id>')
    def python_script(script_id):
        from services import python_scripts as host_scripts

        row = host_scripts.get_script(script_id)
        if not row:
            return jsonify({'ok': False, 'error': 'not found', 'key': 'ai.pythonUnknown'}), 404
        return jsonify({'ok': True, 'script': row})

    @blueprint.post('/python/scripts/<script_id>/fork')
    def fork_script(script_id):
        from services import python_scripts as host_scripts

        refusal = machine_refusal()
        if refusal is not None:
            return refusal
        payload = body()
        try:
            return jsonify(
                {
                    'ok': True,
                    'script': host_scripts.fork_script(
                        script_id, str(payload.get('id') or ''), bool(payload.get('overwrite'))
                    ),
                }
            )
        except Exception as exc:
            return host_refusal(exc)

    @blueprint.delete('/python/scripts/<script_id>')
    def delete_script(script_id):
        from services import python_scripts as host_scripts

        refusal = machine_refusal()
        if refusal is not None:
            return refusal
        try:
            return jsonify({'ok': True, 'deleted': host_scripts.delete_script(script_id)})
        except Exception as exc:
            return host_refusal(exc)

    @blueprint.post('/python/run')
    def python_run():
        from services import python_runtime as host_runtime
        from services import python_scripts as host_scripts

        payload = body()
        script = host_scripts.get_script(str(payload.get('script_id') or '')) if payload.get('script_id') else None
        inline = str(payload.get('code') or '').strip()
        if inline:
            refusal = machine_refusal()
            if refusal is not None:
                return refusal
        code = str(inline or (script or {}).get('code') or '')
        if not code:
            return jsonify({'ok': False, 'error': 'no script/code', 'key': 'ai.pythonUnknown'}), 400
        try:
            result = host_runtime.run_code(
                code,
                payload.get('rows') if isinstance(payload.get('rows'), list) else [],
                payload.get('args') if isinstance(payload.get('args'), dict) else {},
                timeout=int_arg(payload.get('timeout'), 120, 1, 3600),
                max_rows=int_arg(payload.get('max_rows'), 1000, 1, host_runtime.MAX_OUTPUT_ROWS),
                label=str((script or {}).get('name') or 'inline'),
            )
        except Exception as exc:
            return host_refusal(exc)
        if not result['wrote_output']:
            return jsonify({'ok': False, 'error': 'script wrote no output', 'key': 'ai.pythonNoOutput'}), 400
        return jsonify(
            {
                'ok': True,
                'rows': len(result['rows']),
                'sample': result['rows'][:20],
                'stdout': result['stdout'],
                'stderr': result['stderr'],
                'duration_ms': result['duration_ms'],
                'interpreter': result['interpreter'],
                'truncated': result['truncated'],
            }
        )
