"""The Python extension as agent tools: the saved script library, its files, and one bounded run.

The product already had this surface — a per-account script library shared by the canvas's Python
node and the panel — but the engine swap left the model without the tools, so the `python` skill
taught verbs nothing could run. These handlers are thin: ``services.python_scripts`` owns the library
and ``services.python_runtime`` owns the contract (``CIXI_INPUT``/``CIXI_OUTPUT`` JSONL) and every
capability refusal (cloud, disabled, missing interpreter).

It is not a sandbox, and the descriptions say so. Writing a script or a workspace file is a
machine-level act (one library serves every account), so it needs the machine-admin policy and is
refused by name on a hosted account; running a STORED script is ordinary account work.
"""

from ai.errors import AIError
from ai.tools.shared import _int_arg
from ai.types import ToolSpec

#: What one read of a script body may contribute. Editing needs the whole thing; a 200 KB file does
#: not, and the cut is reported so the model asks for a narrower look instead of assuming.
SCRIPT_CHARS = 40000
#: Rows a run may read inline. The canvas node is the way to process a whole table.
RUN_ROWS = 5000


def _refuse_cloud() -> None:
    """The extension runs local code on the host; a hosted deployment has no such host."""
    from core.config import Config

    if Config.CLOUD_MODE:
        raise AIError('ai.pythonCloud', kind='capability')


def _refuse_machine() -> None:
    """One library and one interpreter per machine: only its administrator writes to them."""
    from runtime import policy

    if not policy.may_administer_machine():
        raise AIError(policy.machine_refusal_key(), kind='refused')


def _unknown(reference: str) -> AIError:
    return AIError('ai.pythonUnknown', kind='not_found', script=str(reference or ''))


def tool_python_scripts(_args: dict, _ctx: dict) -> dict:
    """The library: names, purposes and column hints — never every body in one answer."""
    from services import python_scripts as library

    _refuse_cloud()
    rows = [
        {
            key: row.get(key)
            for key in ('id', 'name', 'description', 'inputs', 'outputs', 'tags', 'version', 'builtin', 'updated_at')
        }
        for row in library.all_scripts()
    ]
    return {'ok': True, 'scripts': rows, 'count': len(rows)}


def tool_python_script(args: dict, _ctx: dict) -> dict:
    """One script in full, so a change can be proposed against what it actually says."""
    from services import python_scripts as library

    _refuse_cloud()
    reference = str(args.get('script_id') or '').strip()
    found = library.find_script(reference)
    if not found:
        raise _unknown(reference)
    code = str(found.get('code') or '')
    return {
        'ok': True,
        'script': {**found, 'code': code[:SCRIPT_CHARS]},
        'truncated': len(code) > SCRIPT_CHARS,
    }


def tool_python_save_script(args: dict, _ctx: dict) -> dict:
    """Create or replace one script in the shared library (the canvas node can then reuse it)."""
    from services import python_scripts as library

    _refuse_cloud()
    _refuse_machine()
    payload = {
        'id': str(args.get('id') or '').strip(),
        'name': str(args.get('name') or '').strip(),
        'code': str(args.get('code') or ''),
    }
    for key in ('description', 'inputs', 'outputs', 'tags'):
        if args.get(key) is not None:
            payload[key] = args[key]
    saved = library.save_script(payload)
    return {'ok': True, 'script': {key: saved.get(key) for key in ('id', 'name', 'version', 'updated_at')}}


def tool_python_run(args: dict, ctx: dict) -> dict:
    """Run a STORED script on a bounded sample; returns the shape and a few rows, not the table."""
    from services import python_runtime as runtime
    from services import python_scripts as library

    _refuse_cloud()
    reference = str(args.get('script_id') or '').strip()
    found = library.find_script(reference)
    if not found:
        raise _unknown(reference)
    rows = args.get('rows') if isinstance(args.get('rows'), list) else []
    report = (ctx or {}).get('report')
    on_output = None
    if callable(report):
        report(stage='start', note=str(found.get('name') or 'script'))

        def on_output(line: str) -> None:
            report(stage='stdout', note=line)

    result = runtime.run_script(
        found,
        rows[:RUN_ROWS],
        args.get('args') if isinstance(args.get('args'), dict) else {},
        timeout=_int_arg(args.get('timeout'), 120, 1, 600),
        cancel_event=(ctx or {}).get('cancel_event'),
        max_rows=_int_arg(args.get('max_rows'), 50, 1, 500),
        on_output=on_output,
    )
    produced = result.get('rows') or []
    if callable(report):
        report(stage='done', done=len(produced), total=len(produced), note=str(found.get('name') or ''))
    return {
        'ok': True,
        'script': {'id': found.get('id'), 'name': found.get('name')},
        'row_count': len(produced),
        'columns': sorted({str(key) for row in produced[:20] for key in row}) if produced else [],
        'sample': produced[:5],
        'stdout': result.get('stdout') or '',
        'stderr': result.get('stderr') or '',
        'duration_ms': result.get('duration_ms') or 0,
        'truncated': bool(result.get('truncated')),
    }


def tool_python_files(_args: dict, _ctx: dict) -> dict:
    """What the scripts read and leave behind in this account's Python workspace."""
    from services import python_runtime as runtime

    _refuse_cloud()
    rows = runtime.list_files()[:200]
    return {'ok': True, 'files': rows, 'count': len(rows)}


def tool_python_read(args: dict, _ctx: dict) -> dict:
    """One workspace file, bounded; use it on a path python_files returned."""
    from services import python_runtime as runtime

    _refuse_cloud()
    name = str(args.get('name') or '').strip()
    if not name:
        raise AIError('ai.toolRefused', kind='bad_request', tool='python_read', reason='name is missing')
    found = runtime.read_file(name, max_bytes=_int_arg(args.get('max_bytes'), 20000, 1, runtime.MAX_FILE_BYTES))
    return {'ok': True, 'name': name, **found}


def tool_python_write(args: dict, _ctx: dict) -> dict:
    """Write one workspace file for the scripts to read (a CSV, a config, an intermediate result)."""
    from services import python_runtime as runtime

    _refuse_cloud()
    _refuse_machine()
    name = str(args.get('name') or '').strip()
    if not name:
        raise AIError('ai.toolRefused', kind='bad_request', tool='python_write', reason='name is missing')
    written = runtime.write_file(name, str(args.get('content') or ''))
    return {'ok': True, 'name': name, **written}


TOOLS = (
    ToolSpec(
        'python_scripts',
        'List the saved Python scripts (id, name, purpose, column hints). Read this before inventing a '
        'new script: one that already exists is cheaper to run and is what the canvas node reuses. '
        'Not for reading the code body — that is python_script.',
        {'type': 'object', 'properties': {}},
        handler=tool_python_scripts,
        permission='read:python',
    ),
    ToolSpec(
        'python_script',
        'Read one saved script in full (id or name), so a change can be proposed against its actual code. '
        'Bodies over 40,000 characters are cut and the cut is reported.',
        {
            'type': 'object',
            'properties': {'script_id': {'type': 'string', 'description': 'Script id or exact name.'}},
            'required': ['script_id'],
        },
        handler=tool_python_script,
        permission='read:python',
    ),
    ToolSpec(
        'python_save_script',
        'Create or replace a saved script (id, name, code, optional description/inputs/outputs). The '
        'library is shared by every account on this machine, so this needs the machine administrator '
        'and is refused by name on a hosted account. Not a sandbox: say what the code touches.',
        {
            'type': 'object',
            'properties': {
                'id': {'type': 'string', 'description': 'Lower snake id, e.g. clean_city_column.'},
                'name': {'type': 'string'},
                'code': {'type': 'string', 'description': 'The script body (CIXI_INPUT/CIXI_OUTPUT).'},
                'description': {'type': 'string'},
                'inputs': {'type': 'array', 'items': {'type': 'string'}},
                'outputs': {'type': 'array', 'items': {'type': 'string'}},
                'tags': {'type': 'array', 'items': {'type': 'string'}},
            },
            'required': ['id', 'name', 'code'],
        },
        handler=tool_python_save_script,
        permission='write:python',
    ),
    ToolSpec(
        'python_run',
        'Run a SAVED script on at most 5,000 inline rows and answer the shape plus a five-row sample. '
        'Use it to check a script before putting it on the canvas; the whole table belongs in a Python '
        'node. Refuses an unknown script, a missing/disabled interpreter and a hosted deployment.',
        {
            'type': 'object',
            'properties': {
                'script_id': {'type': 'string', 'description': 'Script id or exact name.'},
                'rows': {'type': 'array', 'items': {'type': 'object'}},
                'args': {'type': 'object'},
                'max_rows': {'type': 'integer', 'minimum': 1, 'maximum': 500},
                'timeout': {'type': 'integer', 'minimum': 1, 'maximum': 600},
            },
            'required': ['script_id'],
        },
        handler=tool_python_run,
        permission='exec:python',
    ),
    ToolSpec(
        'python_files',
        'List files in this account’s Python workspace (what the scripts read and leave behind). Use it '
        'before python_read; do not walk the folder into context.',
        {'type': 'object', 'properties': {}},
        handler=tool_python_files,
        permission='read:python',
    ),
    ToolSpec(
        'python_read',
        'Read one workspace file as text (default 20,000 bytes). Use it on a name python_files returned.',
        {
            'type': 'object',
            'properties': {
                'name': {'type': 'string'},
                'max_bytes': {'type': 'integer', 'minimum': 1},
            },
            'required': ['name'],
        },
        handler=tool_python_read,
        permission='read:python',
    ),
    ToolSpec(
        'python_write',
        'Write one workspace file (CSV/config/intermediate) for a script to read. Machine-level: it '
        'needs the machine administrator and is refused by name on a hosted account.',
        {
            'type': 'object',
            'properties': {
                'name': {'type': 'string'},
                'content': {'type': 'string'},
            },
            'required': ['name', 'content'],
        },
        handler=tool_python_write,
        permission='write:python',
    ),
)
