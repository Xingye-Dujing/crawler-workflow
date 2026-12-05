---
name: cixi-canvas
description: >-
  Edit one node or wire at a time on the open canvas.
---

# canvas

**When to use.** Edit one node or wire at a time on the open canvas.

**When not to.** Do not rewrite the whole graph with these verbs; use workflow.update for a full draft.

## Operations

### `canvas.add_node`

Add ONE node to a SAVED workflow and return its new id (for example node-3). Params are seeded from the node type and merged with the ones you pass. Call workflow_schema first if the type is unknown. Writes the file, not the browser draft; reload_required says whether the open canvas must be reopened.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `name` | string | yes |  |
| `type` | string | yes |  |
| `title` | string | no |  |
| `params` | object | no |  |
| `x` | integer | no |  |
| `y` | integer | no |  |

- CLI: `cixi canvas add_node <name> <type> [--title <title>] [--params <params>] [--x <x>] [--y <y>] --json`
- MCP tool: `canvas_add_node`
- HTTP: `POST /api/operations/canvas/add_node`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `canvas.connect`

Wire a source node to a target node in a saved workflow. Idempotent: an existing wire is reported with created=false instead of failing.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `name` | string | yes |  |
| `source` | string | yes |  |
| `target` | string | yes |  |

- CLI: `cixi canvas connect <name> <source> <target> --json`
- MCP tool: `canvas_connect`
- HTTP: `POST /api/operations/canvas/connect`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `canvas.disconnect`

Remove the wire(s) from a source node to a target node in a saved workflow; removing a wire that is not there answers removed_connections=0 rather than failing.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `name` | string | yes |  |
| `source` | string | yes |  |
| `target` | string | yes |  |

- CLI: `cixi canvas disconnect <name> <source> <target> --json`
- MCP tool: `canvas_disconnect`
- HTTP: `POST /api/operations/canvas/disconnect`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `canvas.remove_node`

Remove ONE node and every wire that touches it from a saved workflow. Refused when it is the last node.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `name` | string | yes |  |
| `node_id` | string | yes |  |

- CLI: `cixi canvas remove_node <name> <node_id> --json`
- MCP tool: `canvas_remove_node`
- HTTP: `POST /api/operations/canvas/remove_node`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `canvas.update_node`

Change ONE node of a saved workflow: title, params (merged, not replaced) or position. The node type cannot be changed. Use canvas_add_node plus canvas_connect instead.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `name` | string | yes |  |
| `node_id` | string | yes |  |
| `title` | string | no |  |
| `params` | object | no |  |
| `x` | integer | no |  |
| `y` | integer | no |  |

- CLI: `cixi canvas update_node <name> <node_id> [--title <title>] [--params <params>] [--x <x>] [--y <y>] --json`
- MCP tool: `canvas_update_node`
- HTTP: `POST /api/operations/canvas/update_node`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
