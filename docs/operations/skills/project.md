---
name: cixi-project
description: >-
  Open, close, inspect or restrict a project directory, and read/write its workflow files.
---

# project

**When to use.** Open, close, inspect or restrict a project directory, and read/write its workflow files.

**When not to.** A project's agent boundary is the owner's decision; a host cannot lift or rewrite it.

## Operations

### `project.close`

Return the canvas, run ledger and exports to the account tree. Refused while a run is live.

_No arguments._

- CLI: `cixi project close --json`
- MCP tool: `project_close`
- HTTP: `POST /api/operations/project/close`
- Refusals: `project.busy` — read the sentence, do not retry unchanged.

### `project.init`

Create .cixi/ in a directory (workflows, datasets, runs, exports), or return the existing one. allowed_groups writes the boundary an external host is held to; the owner is never limited.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `project` | string | yes |  |
| `name` | string | no |  |
| `allowed_groups` | array | no | Operation groups a host may use, e.g. dataset, run, workflow. Empty = all. |

- CLI: `cixi project init <project> [--name <name>] [--allowed-groups <allowed_groups>] --json`
- MCP tool: `project_init`
- HTTP: `POST /api/operations/project/init`
- Refusals: `project.exists`, `project.invalid` — read the sentence, do not retry unchanged.

### `project.open`

Bind the canvas, the run ledger and the export folder to this .cixi/ project until project.close. Refused while a run is live or queued.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `project` | string | yes |  |

- CLI: `cixi project open <project> --json`
- MCP tool: `project_open`
- HTTP: `POST /api/operations/project/open`
- Refusals: `project.unknown`, `project.invalid`, `project.busy` — read the sentence, do not retry unchanged.

### `project.policy`

Which operation groups an external host may use in this project, plus this build’s full group vocabulary. Empty means unrestricted; the owner is never limited. Defaults to the open project.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `project` | string | no | Defaults to the open project. |

- CLI: `cixi project policy [--project <project>] --json`
- MCP tool: `project_policy`
- HTTP: `POST /api/operations/project/policy`
- Refusals: `project.unknown`, `project.invalid` — read the sentence, do not retry unchanged.

### `project.policy_write`

Replace the groups a host may use. An empty list removes the boundary. The owner’s own CLI and panel are never limited by it; a host under a boundary may not call this.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `project` | string | yes |  |
| `allowed_groups` | array | yes | Groups from project.policy; [] removes the boundary. |

- CLI: `cixi project policy_write <project> [--allowed-groups <allowed_groups>] --json`
- MCP tool: `project_policy_write`
- HTTP: `POST /api/operations/project/policy_write`
- Refusals: `project.unknown`, `project.invalid`, `project.groupUnknown` — read the sentence, do not retry unchanged.

### `project.status`

Project name, workflow/dataset/run/export counts. Defaults to the open project; pass a root to ask about another one.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `project` | string | no | Defaults to the open project. |

- CLI: `cixi project status [--project <project>] --json`
- MCP tool: `project_status`
- HTTP: `POST /api/operations/project/status`
- Refusals: `project.unknown`, `project.invalid` — read the sentence, do not retry unchanged.

### `project.workflow_list`

Workflow files in the project with the revision each one currently has.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `project` | string | yes |  |

- CLI: `cixi project workflow_list <project> --json`
- MCP tool: `project_workflow_list`
- HTTP: `POST /api/operations/project/workflow_list`
- Refusals: `project.unknown` — read the sentence, do not retry unchanged.

### `project.workflow_read`

One workflow file and its revision; pass the revision back when writing.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `project` | string | yes |  |
| `name` | string | yes |  |

- CLI: `cixi project workflow_read <project> <name> --json`
- MCP tool: `project_workflow_read`
- HTTP: `POST /api/operations/project/workflow_read`
- Refusals: `project.unknown`, `workflow.unknown` — read the sentence, do not retry unchanged.

### `project.workflow_write`

Replace a workflow file only if its revision still matches; empty expected_revision creates it.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `project` | string | yes |  |
| `name` | string | yes |  |
| `workflow` | object | yes |  |
| `expected_revision` | string | no | default `` |

- CLI: `cixi project workflow_write <project> <name> [--workflow <workflow>] [--expected-revision <expected_revision>] --json`
- MCP tool: `project_workflow_write`
- HTTP: `POST /api/operations/project/workflow_write`
- `--dry-run` / `dry_run: true` returns what would be written and writes nothing.
- Refusals: `project.unknown`, `workflow.invalid`, `workflow.revision_conflict` — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
