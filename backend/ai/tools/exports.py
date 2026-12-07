"""The export shelf: the files runs and manual exports leave behind.

Split out of ``workflows.py`` when that module crossed the 600-line ceiling. The workflow verbs stay
there; the shelf is its own domain (list the grouped tree, delete one file), and the two read the
same export writer the panels do.
"""

import os

from ai.errors import AIError
from ai.tools.shared import audit_tool
from ai.types import ToolSpec


def tool_export_list(_args: dict, _ctx: dict) -> dict:
    """The export shelf as the grouped tree: one row per run/manual folder, files inside."""
    from runtime import paths, stores

    from services.exports.groups import build_tree

    groups = build_tree(
        paths.active().export_dir,
        stores.get_run_store().run_ledger(),
        limit=100,
    )
    from services import documents

    return {
        'groups': [
            {
                'id': group['id'],
                'label': group['label'],
                'kind': group['kind'],
                'run_id': group.get('run_id') or '',
                'files': [row['name'] for row in group['files']],
                'handles': {
                    row['name']: documents.mint('exports', g=group['id'], n=row['name']) for row in group['files']
                },
            }
            for group in groups
        ],
        'count': sum(len(group['files']) for group in groups),
    }


def tool_export_delete(args: dict, ctx: dict) -> dict:
    """Delete one exported file; the act is audited."""
    from runtime import paths, stores

    from services.exports.browser import delete_export_file
    from services.exports.groups import resolve_listed_member

    name = str(args.get('name') or '').strip()
    if not name:
        raise AIError('ai.toolRefused', kind='bad_request', tool='export_delete', reason='name is missing')
    store = stores.get_run_store()
    row = store.find_file(name)
    group = str(args.get('group') or '').strip() or str((row or {}).get('group') or '')
    path, resolved_group = resolve_listed_member(paths.active().export_dir, group, name)
    if not path or not delete_export_file(os.path.dirname(path), os.path.basename(path)):
        raise AIError('ai.exportNotFound', kind='not_found', name=name)
    store.forget_file(name, group=resolved_group or group)
    audit_tool('export_delete', name, ctx)
    return {'ok': True, 'deleted': name, 'group': resolved_group or group}


TOOLS = (
    ToolSpec(
        'export_list',
        'List the account’s exported files grouped by the run/manual folder that owns them; '
        'each group names its folder id and file names.',
        {'type': 'object', 'properties': {}},
        handler=tool_export_list,
        permission='read:project',
    ),
    ToolSpec(
        'export_delete',
        'Delete one exported file by name, optionally narrowed to its group folder. The deletion is logged.',
        {
            'type': 'object',
            'properties': {'name': {'type': 'string'}, 'group': {'type': 'string'}},
            'required': ['name'],
        },
        handler=tool_export_delete,
        permission='write:project',
    ),
)
