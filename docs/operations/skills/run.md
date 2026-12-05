---
name: cixi-run
description: >-
  Inspect, stop or rerun parts of a run, and read its console.
---

# run

**When to use.** Inspect, stop or rerun parts of a run, and read its console.

**When not to.** Rerunning a node drops its rows: it spends real work and needs the owner's consent.

## Operations

### `run.cmd`

Run ONE whitelisted program (python, git, node, pytest, catbus, curl, …) without a shell and return its exit code, stdout and stderr. No pipes, redirects or command separators; not for long jobs (start a run instead) and never as a way to read a file (use the file tools). Machine-level: refused by name on a hosted account.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `command` | string | yes | Program and arguments, e.g. "git status". |
| `timeout` | integer | no |  |

- CLI: `cixi run cmd <command> [--timeout <timeout>] --json`
- MCP tool: `run_cmd`
- HTTP: `POST /api/operations/run/cmd`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `run.console`

Read the tail of a run’s durable console.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `run_id` | string | no |  |
| `limit` | integer | no |  |

- CLI: `cixi run console [--run-id <run_id>] [--limit <limit>] --json`
- MCP tool: `run_console`
- HTTP: `POST /api/operations/run/console`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `run.list`

List the most recent runs in this account with their status and row counts. Use it to find a run id; for what happened inside one run, read run_status or app_errors instead. Never use it to explain a failure or to re-run one; that is app_errors, run_status or rerun_node.

_No arguments._

- CLI: `cixi run list --json`
- MCP tool: `run_list`
- HTTP: `POST /api/operations/run/list`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `run.log`

One page of a run console, optionally filtered by level.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `run_id` | string | yes |  |
| `limit` | integer | no | default `200` |
| `level` | string | no |  |

- CLI: `cixi run log <run_id> [--limit <limit>] [--level <level>] --json`
- MCP tool: `run_log`
- HTTP: `POST /api/operations/run/log`
- Refusals: `run.unknown` — read the sentence, do not retry unchanged.

### `run.rerun_node`

Re-run ONE failed node and everything downstream of it, as a resume of the run that produced it. It does NOT load or replace the canvas: the SAVED workflow file is read, must still match the run record, and the kept upstream rows are reused. Refuses by name when the file is missing, the canvas changed, the node is unknown or the run is live.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `run_id` | string | yes | The failed run whose subtree should run again. |
| `workflow_name` | string | yes | The SAVED workflow file that produced the run. Never load it onto the canvas; the file must still match the run record. |
| `node_id` | string | yes | The failed node; its downstream runs again too. |

- CLI: `cixi run rerun_node <run_id> <workflow_name> <node_id> --json`
- MCP tool: `run_rerun_node`
- HTTP: `POST /api/operations/run/rerun_node`
- Consent: the owner must grant this exact call (`cixi approval grant <digest>`).
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `run.status`

Read one run and its per-node status; use this before diagnosing a failure. Never use it to re-run a failed node or its downstream: that is rerun_node.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `run_id` | string | no |  |

- CLI: `cixi run status [--run-id <run_id>] --json`
- MCP tool: `run_status`
- HTTP: `POST /api/operations/run/status`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
