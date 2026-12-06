---
name: cixi-workflow
description: >-
  Read, validate, run or replace a saved workflow, and edit the open canvas file.
---

# workflow

**When to use.** Read, validate, run or replace a saved workflow, and edit the open canvas file.

**When not to.** Running spends accounts and time; validate first and let the owner consent to a run.

## Operations

### `workflow.create`

Create a NEW saved workflow file. Refused if the name already exists (use workflow_update to change a file, or workflow_rename to keep both). The draft is validated first; the open canvas is NOT replaced — the user opens the file when they want it.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `name` | string | yes |  |
| `workflow` | object | yes |  |
| `summary` | string | no |  |

- CLI: `cixi workflow create <name> [--workflow <workflow>] [--summary <summary>] --json`
- MCP tool: `workflow_create`
- HTTP: `POST /api/operations/workflow/create`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `workflow.current`

Tell which workflow file the user has OPEN right now (file name, run name, unsaved state, selected node, every node id/type/title and the wires — node rows carry NO params (`params_omitted: true`). `state` says which canvas it is: new (empty, never saved), unsaved (no file yet — a new canvas after edits or an AI draft that was loaded), opened (a saved file, untouched) or edited (a saved file with unsaved edits). Call this first when the user says “当前工作流 / 我打开的这个 / 这个画布”, and call it AGAIN for every new question about the open file’s state: a result from an earlier turn describes the canvas as it was then, so answering a later “现在是什么状态” from it can be wrong. `other_canvases` names OTHER windows/tabs that still report a canvas — tell the user about them instead of claiming this is the only canvas open. Never use it to validate a draft or to change a node: that is workflow_validate (omit its body to check this canvas), or canvas_add_node / canvas_update_node / canvas_connect.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `name` | string | no |  |
| `node_id` | string | no |  |

- CLI: `cixi workflow current [--name <name>] [--node-id <node_id>] --json`
- MCP tool: `workflow_current`
- HTTP: `POST /api/operations/workflow/current`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `workflow.delete`

Delete one saved workflow. The deletion is logged.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `name` | string | yes |  |

- CLI: `cixi workflow delete <name> --json`
- MCP tool: `workflow_delete`
- HTTP: `POST /api/operations/workflow/delete`
- Consent: the owner must grant this exact call (`cixi approval grant <digest>`).
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `workflow.export`

Write a project bundle (the workflow plus the datasets and reusable templates it reads) into this account’s export directory; returns the downloadable file name.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `name` | string | yes |  |

- CLI: `cixi workflow export <name> --json`
- MCP tool: `workflow_export`
- HTTP: `POST /api/operations/workflow/export`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `workflow.list`

List this account’s saved workflows with node counts, labels, size and a broken flag.

_No arguments._

- CLI: `cixi workflow list --json`
- MCP tool: `workflow_list`
- HTTP: `POST /api/operations/workflow/list`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `workflow.node`

Read ONE node of the open (or named) workflow in full: params, upstream/downstream wires, the declared parameters of its type, and — when a run is given or one exists — its last status, row count and a 5-row sample of the output.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `node_id` | string | yes |  |
| `name` | string | no |  |
| `run_id` | string | no |  |

- CLI: `cixi workflow node <node_id> [--name <name>] [--run-id <run_id>] --json`
- MCP tool: `workflow_node`
- HTTP: `POST /api/operations/workflow/node`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `workflow.read`

Read one saved workflow file in full (nodes, connections, settings) before editing it.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `name` | string | yes |  |

- CLI: `cixi workflow read <name> --json`
- MCP tool: `workflow_read`
- HTTP: `POST /api/operations/workflow/read`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `workflow.rename`

Rename a saved workflow. A name that already exists is refused, never overwritten.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `name` | string | yes |  |
| `new_name` | string | yes |  |

- CLI: `cixi workflow rename <name> <new_name> --json`
- MCP tool: `workflow_rename`
- HTTP: `POST /api/operations/workflow/rename`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `workflow.run`

Start a SAVED workflow through the same start path as a scheduled run. Queues when the server is busy instead of refusing; returns the run id.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `name` | string | yes |  |

- CLI: `cixi workflow run <name> --json`
- MCP tool: `workflow_run`
- HTTP: `POST /api/operations/workflow/run`
- Consent: the owner must grant this exact call (`cixi approval grant <digest>`).
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `workflow.schema`

Read the complete legal vocabulary: every node type with its seed parameters, the workflow file shape and the rules. Call this before writing a workflow draft.

_No arguments._

- CLI: `cixi workflow schema --json`
- MCP tool: `workflow_schema`
- HTTP: `POST /api/operations/workflow/schema`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `workflow.stop`

Stop the account’s live run (or the queued one it is waiting behind). Safe to call when nothing is running; returns idle=true then. Everything already produced is kept.

_No arguments._

- CLI: `cixi workflow stop --json`
- MCP tool: `workflow_stop`
- HTTP: `POST /api/operations/workflow/stop`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `workflow.update`

Replace a saved workflow with a validated draft under the SAME name. Refused if the name does not exist or the draft is not loadable; prefer a workflow artifact card when the user should apply it.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `name` | string | yes |  |
| `workflow` | object | yes |  |
| `summary` | string | no |  |

- CLI: `cixi workflow update <name> [--workflow <workflow>] [--summary <summary>] --json`
- MCP tool: `workflow_update`
- HTTP: `POST /api/operations/workflow/update`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `workflow.validate`

Check a workflow before it runs: node types, params shape, wires and the engine’s own Run gate. OMIT `workflow` to check the canvas the user has open (the saved file or its unsaved draft — the same payload the Run button checks); never rebuild that canvas from workflow_current’s node list, which carries no params and makes every node look empty. Pass `name` for one saved file, or `workflow` for a draft you wrote.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `workflow` | object | no |  |
| `name` | string | no |  |

- CLI: `cixi workflow validate [--workflow <workflow>] [--name <name>] --json`
- MCP tool: `workflow_validate`
- HTTP: `POST /api/operations/workflow/validate`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
