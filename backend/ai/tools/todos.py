"""The user's own task list: list, add, update, finish, delete.

The list is the person's, not the plan's. These tools exist so the assistant can help when asked
("记一下这条", "把第 2 步加到待办"), never so it can quietly restructure the list: nothing here
reorders, and a deletion is the one destructive verb.
"""

from __future__ import annotations

from ai.errors import AIError
from ai.types import ToolSpec
from services import todos
from services.todos import TodoError


def _refused(exc: TodoError) -> AIError:
    return AIError(exc.key, kind='bad_request', **exc.params)


def tool_todo_list(args: dict, _ctx: dict) -> dict:
    try:
        rows = todos.items(
            list_id=str(args.get('list_id') or ''),
            status=str(args.get('status') or ''),
            limit=int(args.get('limit') or 100),
        )
        return {'lists': todos.lists(), 'todos': rows, 'count': len(rows)}
    except (TodoError, TypeError, ValueError) as exc:
        raise (
            _refused(exc)
            if isinstance(exc, TodoError)
            else AIError('ai.toolRefused', kind='bad_request', tool='todo_list', reason=str(exc))
        ) from exc


def tool_todo_add(args: dict, ctx: dict) -> dict:
    title = str(args.get('title') or '').strip()
    if not title:
        raise AIError('ai.toolRefused', kind='bad_request', tool='todo_add', reason='title is missing')
    try:
        return todos.add(
            title,
            notes_md=str(args.get('notes_md') or ''),
            list_id=str(args.get('list_id') or todos.INBOX),
            due_date=str(args.get('due_date') or ''),
            priority=args.get('priority') or 0,
            origin=str(args.get('origin') or 'ai'),
            conversation_id=str(args.get('conversation_id') or (ctx or {}).get('conversation_id') or ''),
        )
    except TodoError as exc:
        raise _refused(exc) from exc


def tool_todo_update(args: dict, _ctx: dict) -> dict:
    todo_id = str(args.get('todo_id') or '').strip()
    if not todo_id:
        raise AIError('ai.toolRefused', kind='bad_request', tool='todo_update', reason='todo_id is missing')
    fields = {
        key: args[key]
        for key in ('title', 'notes_md', 'list_id', 'due_date', 'priority', 'tags')
        if key in args and args[key] is not None
    }
    try:
        return todos.update(todo_id, **fields)
    except TodoError as exc:
        raise _refused(exc) from exc


def tool_todo_complete(args: dict, _ctx: dict) -> dict:
    todo_id = str(args.get('todo_id') or '').strip()
    if not todo_id:
        raise AIError('ai.toolRefused', kind='bad_request', tool='todo_complete', reason='todo_id is missing')
    try:
        return todos.complete(todo_id, bool(args.get('done', True)))
    except TodoError as exc:
        raise _refused(exc) from exc


def tool_todo_delete(args: dict, ctx: dict) -> dict:
    from ai.tools.shared import audit_tool

    todo_id = str(args.get('todo_id') or '').strip()
    if not todo_id:
        raise AIError('ai.toolRefused', kind='bad_request', tool='todo_delete', reason='todo_id is missing')
    if not todos.delete(todo_id):
        raise AIError('todo.unknown', kind='not_found', id=todo_id)
    audit_tool('todo_delete', todo_id, ctx or {})
    return {'ok': True, 'deleted': todo_id}


_TOOL_ID = {'type': 'string', 'description': 'The todo row id from todo_list or todo_add.'}

TOOLS = (
    ToolSpec(
        'todo_list',
        'List the user’s own todos (optionally one list or one status). This is not the assistant plan.',
        {
            'type': 'object',
            'properties': {
                'list_id': {'type': 'string'},
                'status': {'type': 'string', 'enum': list(todos.STATUSES)},
                'limit': {'type': 'integer'},
            },
        },
        handler=tool_todo_list,
        permission='read:todos',
    ),
    ToolSpec(
        'todo_add',
        'Add one item to the user’s todo list. Only when the user asked to record it, or for a plan '
        'step they chose to convert.',
        {
            'type': 'object',
            'properties': {
                'title': {'type': 'string'},
                'notes_md': {'type': 'string'},
                'list_id': {'type': 'string'},
                'due_date': {'type': 'string', 'description': 'Local calendar date, YYYY-MM-DD.'},
                'priority': {'type': 'integer', 'minimum': 0, 'maximum': 3},
                'origin': {'type': 'string', 'enum': list(todos.ORIGINS)},
                'conversation_id': {'type': 'string'},
            },
            'required': ['title'],
        },
        handler=tool_todo_add,
        permission='write:todos',
    ),
    ToolSpec(
        'todo_update',
        'Edit one todo’s title, notes, list, due date, priority or tags. Never reorders the list.',
        {
            'type': 'object',
            'properties': {
                'todo_id': _TOOL_ID,
                'title': {'type': 'string'},
                'notes_md': {'type': 'string'},
                'list_id': {'type': 'string'},
                'due_date': {'type': 'string'},
                'priority': {'type': 'integer', 'minimum': 0, 'maximum': 3},
                'tags': {'type': 'string'},
            },
            'required': ['todo_id'],
        },
        handler=tool_todo_update,
        permission='write:todos',
    ),
    ToolSpec(
        'todo_complete',
        'Mark one todo done (or reopen it with done=false). Finishing is the user’s call: do it when '
        'they say it is finished.',
        {
            'type': 'object',
            'properties': {'todo_id': _TOOL_ID, 'done': {'type': 'boolean', 'default': True}},
            'required': ['todo_id'],
        },
        handler=tool_todo_complete,
        permission='write:todos',
    ),
    ToolSpec(
        'todo_delete',
        'Delete one todo permanently. The user must have asked for this exact item.',
        {
            'type': 'object',
            'properties': {'todo_id': _TOOL_ID},
            'required': ['todo_id'],
        },
        handler=tool_todo_delete,
        permission='write:todos',
    ),
)
