---
name: cixi-workspace
description: >-
  Import a local table file or run one whitelisted program on this machine.
---

# workspace

**When to use.** Import a local table file or run one whitelisted program on this machine.

**When not to.** Machine-level: refused by name on a hosted account, and never a general shell.

## Operations

### `workspace.import`

Import a local table file (CSV/TSV/TXT/Excel/JSON or a bibliographic export) as a dataset, with the same parser the upload panel uses. Use data/upload for an attachment the user sent; this is for a path on this machine. Machine-level: refused by name on a hosted account.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `path` | string | yes | Absolute path to the file. |
| `name` | string | no | Dataset name; defaults to the file name. |

- CLI: `cixi workspace import <path> [--name <name>] --json`
- MCP tool: `workspace_import`
- HTTP: `POST /api/operations/workspace/import`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
