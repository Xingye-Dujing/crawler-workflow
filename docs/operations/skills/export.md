---
name: cixi-export
description: >-
  List or delete deliverables the product wrote into the export folder.
---

# export

**When to use.** List or delete deliverables the product wrote into the export folder.

**When not to.** Deleting is irreversible: it needs the owner's consent and is never a cleanup shortcut.

## Operations

### `export.delete`

Delete one exported file by name, optionally narrowed to its group folder. The deletion is logged.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `name` | string | yes |  |
| `group` | string | no |  |

- CLI: `cixi export delete <name> [--group <group>] --json`
- MCP tool: `export_delete`
- HTTP: `POST /api/operations/export/delete`
- Consent: the owner must grant this exact call (`cixi approval grant <digest>`).
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `export.list`

List the account’s exported files grouped by the run/manual folder that owns them; each group names its folder id and file names.

_No arguments._

- CLI: `cixi export list --json`
- MCP tool: `export_list`
- HTTP: `POST /api/operations/export/list`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
