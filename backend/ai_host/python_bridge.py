"""The framework's Python seams over the product's one script library and interpreter."""

from __future__ import annotations

from runtime.settings import get_setting


class ProductScriptLibrary:
    """``ScriptLibrary``'s interface over the product's ONE saved-script library."""

    def all(self, _account: str) -> list[dict]:
        from services import python_scripts

        return python_scripts.all_scripts()

    def get(self, _account: str, script_id: str) -> dict:
        from services import python_scripts

        return python_scripts.find_script(str(script_id or '')) or {}

    def code(self, _account: str, script_id: str) -> str:
        return str(self.get(_account, script_id).get('code') or '')

    def save(self, _account: str, payload: dict) -> dict:
        from services import python_scripts

        return python_scripts.save_script(dict(payload or {}))

    def fork(self, _account: str, script_id: str) -> dict:
        from services import python_scripts

        return python_scripts.fork_script(str(script_id or ''))

    def delete(self, _account: str, script_id: str) -> bool:
        from services import python_scripts

        return python_scripts.delete_script(str(script_id or ''))


class ProductPythonRuntime:
    """The framework Python tools over the product's interpreter discovery and runner."""

    def status(self, _settings=None) -> dict:
        from services import python_runtime

        found = python_runtime.interpreter()
        return {
            'available': bool(found.get('available')),
            'interpreter': str(found.get('path') or ''),
            'version': str(found.get('version') or ''),
            'enabled': bool(get_setting('ai_allow_python')),
            'contract': {
                'input': 'CIXI_INPUT (path to JSON Lines)',
                'output': 'CIXI_OUTPUT (path to JSON Lines)',
                'args': 'CIXI_ARGS (JSON in the environment)',
            },
            'sandbox': False,
        }

    def run_code(self, code, *, rows=None, args=None, timeout=10, python_bin='', cancel_event=None, **kwargs) -> dict:
        from services import python_runtime

        # The product discovers its own interpreter (`ai_python_path`, mapped from the framework's
        # `python.path`); the engine's explicit binary is therefore already the same answer.
        del python_bin
        result = python_runtime.run_code(
            str(code or ''),
            list(rows or []),
            dict(args or {}),
            timeout=int(timeout or 10),
            cancel_event=cancel_event,
            max_rows=int(kwargs.get('max_rows') or 1000),
        )
        result.setdefault('row_count', len(result.get('rows') or []))
        return result
