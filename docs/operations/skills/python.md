---
name: cixi-python
description: >-
  Keep and run Python scripts in the product's own script library (local only).
---

# python

**When to use.** Keep and run Python scripts in the product's own script library (local only).

**When not to.** Not a sandbox and not a way to reach the network: say so before running untrusted code.

## Operations

### `python.files`

List files in this account’s Python workspace (what the scripts read and leave behind). Use it before python_read; do not walk the folder into context.

_No arguments._

- CLI: `cixi python files --json`
- MCP tool: `python_files`
- HTTP: `POST /api/operations/python/files`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `python.read`

Read one workspace file as text (default 20,000 bytes). Use it on a name python_files returned.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `name` | string | yes |  |
| `max_bytes` | integer | no |  |

- CLI: `cixi python read <name> [--max-bytes <max_bytes>] --json`
- MCP tool: `python_read`
- HTTP: `POST /api/operations/python/read`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `python.run`

Run a SAVED script on at most 5,000 inline rows and answer the shape plus a five-row sample. Use it to check a script before putting it on the canvas; the whole table belongs in a Python node. Refuses an unknown script, a missing/disabled interpreter and a hosted deployment.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `script_id` | string | yes | Script id or exact name. |
| `rows` | array | no |  |
| `args` | object | no |  |
| `max_rows` | integer | no |  |
| `timeout` | integer | no |  |

- CLI: `cixi python run <script_id> [--rows <rows>] [--args <args>] [--max-rows <max_rows>] [--timeout <timeout>] --json`
- MCP tool: `python_run`
- HTTP: `POST /api/operations/python/run`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `python.save_script`

Create or replace a saved script (id, name, code, optional description/inputs/outputs). The library is shared by every account on this machine, so this needs the machine administrator and is refused by name on a hosted account. Not a sandbox: say what the code touches.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `id` | string | yes | Lower snake id, e.g. clean_city_column. |
| `name` | string | yes |  |
| `code` | string | yes | The script body (CIXI_INPUT/CIXI_OUTPUT). |
| `description` | string | no |  |
| `inputs` | array | no |  |
| `outputs` | array | no |  |
| `tags` | array | no |  |

- CLI: `cixi python save_script <id> <name> <code> [--description <description>] [--inputs <inputs>] [--outputs <outputs>] [--tags <tags>] --json`
- MCP tool: `python_save_script`
- HTTP: `POST /api/operations/python/save_script`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `python.script`

Read one saved script in full (id or name), so a change can be proposed against its actual code. Bodies over 40,000 characters are cut and the cut is reported.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `script_id` | string | yes | Script id or exact name. |

- CLI: `cixi python script <script_id> --json`
- MCP tool: `python_script`
- HTTP: `POST /api/operations/python/script`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `python.scripts`

List the saved Python scripts (id, name, purpose, column hints). Read this before inventing a new script: one that already exists is cheaper to run and is what the canvas node reuses. Not for reading the code body — that is python_script.

_No arguments._

- CLI: `cixi python scripts --json`
- MCP tool: `python_scripts`
- HTTP: `POST /api/operations/python/scripts`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `python.write`

Write one workspace file (CSV/config/intermediate) for a script to read. Machine-level: it needs the machine administrator and is refused by name on a hosted account.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `name` | string | yes |  |
| `content` | string | yes |  |

- CLI: `cixi python write <name> <content> --json`
- MCP tool: `python_write`
- HTTP: `POST /api/operations/python/write`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
