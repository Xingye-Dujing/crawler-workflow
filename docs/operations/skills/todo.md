---
name: cixi-todo
description: >-
  Keep the user's own todo list: list, add, edit, finish or delete one item.
---

# todo

**When to use.** Keep the user's own todo list: list, add, edit, finish or delete one item.

**When not to.** It is not the per-turn plan: never reorder or bulk-delete, and deleting one is irreversible.

## Operations

### `todo.add`

Add one item to the user’s todo list. Only when the user asked to record it, or for a plan step they chose to convert.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `title` | string | yes |  |
| `notes_md` | string | no |  |
| `list_id` | string | no |  |
| `due_date` | string | no | Local calendar date, YYYY-MM-DD. |
| `priority` | integer | no |  |
| `origin` | string | no |  |
| `conversation_id` | string | no |  |

- CLI: `cixi todo add <title> [--notes-md <notes_md>] [--list-id <list_id>] [--due-date <due_date>] [--priority <priority>] [--origin <origin>] [--conversation-id <conversation_id>] --json`
- MCP tool: `todo_add`
- HTTP: `POST /api/operations/todo/add`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `todo.complete`

Mark one todo done (or reopen it with done=false). Finishing is the user’s call: do it when they say it is finished.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `todo_id` | string | yes | The todo row id from todo_list or todo_add. |
| `done` | boolean | no | default `True` |

- CLI: `cixi todo complete <todo_id> [--done] --json`
- MCP tool: `todo_complete`
- HTTP: `POST /api/operations/todo/complete`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `todo.delete`

Delete one todo permanently. The user must have asked for this exact item.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `todo_id` | string | yes | The todo row id from todo_list or todo_add. |

- CLI: `cixi todo delete <todo_id> --json`
- MCP tool: `todo_delete`
- HTTP: `POST /api/operations/todo/delete`
- Consent: the owner must grant this exact call (`cixi approval grant <digest>`).
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `todo.list`

List the user’s own todos (optionally one list or one status). This is not the assistant plan.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `list_id` | string | no |  |
| `status` | string | no |  |
| `limit` | integer | no |  |

- CLI: `cixi todo list [--list-id <list_id>] [--status <status>] [--limit <limit>] --json`
- MCP tool: `todo_list`
- HTTP: `POST /api/operations/todo/list`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `todo.update`

Edit one todo’s title, notes, list, due date, priority or tags. Never reorders the list.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `todo_id` | string | yes | The todo row id from todo_list or todo_add. |
| `title` | string | no |  |
| `notes_md` | string | no |  |
| `list_id` | string | no |  |
| `due_date` | string | no |  |
| `priority` | integer | no |  |
| `tags` | string | no |  |

- CLI: `cixi todo update <todo_id> [--title <title>] [--notes-md <notes_md>] [--list-id <list_id>] [--due-date <due_date>] [--priority <priority>] [--tags <tags>] --json`
- MCP tool: `todo_update`
- HTTP: `POST /api/operations/todo/update`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
