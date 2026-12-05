---
name: cixi-code
description: >-
  Read this product's own source when the user asks how something is implemented.
---

# code

**When to use.** Read this product's own source when the user asks how something is implemented.

**When not to.** Do not use it to read user data or to run code; it is a read-only source browser.

## Operations

### `code.read`

Read one source file (bounded) for a citation or a patch proposal.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `path` | string | yes |  |
| `lines` | integer | no |  |

- CLI: `cixi code read <path> [--lines <lines>] --json`
- MCP tool: `code_read`
- HTTP: `POST /api/operations/code/read`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `code.search`

Search this checkout’s Python and JavaScript source. Local/desktop snapshot only.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `query` | string | yes |  |

- CLI: `cixi code search <query> --json`
- MCP tool: `code_search`
- HTTP: `POST /api/operations/code/search`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
