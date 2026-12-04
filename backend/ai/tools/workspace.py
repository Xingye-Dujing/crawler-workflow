"""The user's own machine as two verbs: import a local table, run one whitelisted program.

Both were advertised in the README before the engine swap and both lost their tool when the engine
was replaced, leaving the catbus skill teaching calls nothing could run. They are not a shell: a
command is split into argv, checked against a fixed allowlist, executed without a shell, capped and
terminated on Stop; a shell character anywhere is refused by name. Importing a path runs the same
parser the upload panel uses, so columns and row counts agree with every other entry point.

Both are machine-level: a hosted account may not read this machine's folders or run its programs.
"""

from ai.errors import AIError
from ai.tools.shared import _int_arg
from ai.types import ToolSpec


def tool_workspace_import(args: dict, _ctx: dict) -> dict:
    """A local CSV/TSV/Excel/JSON/bibliographic export becomes a dataset, parsed like an upload."""
    from ai import workspace

    path = str(args.get('path') or '').strip()
    if not path:
        raise AIError('ai.toolRefused', kind='bad_request', tool='workspace_import', reason='path is missing')
    return workspace.import_path(path, str(args.get('name') or '').strip(), display=path)


def tool_run_cmd(args: dict, ctx: dict) -> dict:
    """One whitelisted program, no shell; the exit code and both streams come back capped."""
    from ai import workspace

    command = str(args.get('command') or '').strip()
    if not command:
        raise AIError('ai.toolRefused', kind='bad_request', tool='run_cmd', reason='command is missing')
    return workspace.run_command(
        command,
        timeout=_int_arg(args.get('timeout'), 120, 1, workspace.COMMAND_MAX_SECONDS),
        cancel_event=(ctx or {}).get('cancel_event'),
    )


TOOLS = (
    ToolSpec(
        'workspace_import',
        'Import a local table file (CSV/TSV/TXT/Excel/JSON or a bibliographic export) as a dataset, with '
        'the same parser the upload panel uses. Use data/upload for an attachment the user sent; this is '
        'for a path on this machine. Machine-level: refused by name on a hosted account.',
        {
            'type': 'object',
            'properties': {
                'path': {'type': 'string', 'description': 'Absolute path to the file.'},
                'name': {'type': 'string', 'description': 'Dataset name; defaults to the file name.'},
            },
            'required': ['path'],
        },
        handler=tool_workspace_import,
        permission='write:project',
    ),
    ToolSpec(
        'run_cmd',
        'Run ONE whitelisted program (python, git, node, pytest, catbus, curl, …) without a shell and '
        'return its exit code, stdout and stderr. No pipes, redirects or command separators; not for '
        'long jobs (start a run instead) and never as a way to read a file (use the file tools). '
        'Machine-level: refused by name on a hosted account.',
        {
            'type': 'object',
            'properties': {
                'command': {'type': 'string', 'description': 'Program and arguments, e.g. "git status".'},
                'timeout': {'type': 'integer', 'minimum': 1, 'maximum': 300},
            },
            'required': ['command'],
        },
        handler=tool_run_cmd,
        permission='exec:command',
    ),
)
