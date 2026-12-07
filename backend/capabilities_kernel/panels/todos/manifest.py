"""The user's own todo list: a main surface with its lists and items."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='todos',
    title_key='panel.todos.title',
    category='workspace',
    placements=(Placement(host='island', region='main', order=42, renderer='todos', min_width=520),),
    permissions=('read:todos', 'write:todos'),
    resources=('todo.list',),
    actions=('todo.add', 'todo.update', 'todo.complete', 'todo.delete'),
    tools=('todo_list', 'todo_add', 'todo_update', 'todo_complete', 'todo_delete'),
    skills=('todo_keeper',),
    events=('todo.changed',),
)
