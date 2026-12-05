---
name: cixi-docs
description: >-
  Search this product's documentation for how a feature works.
---

# docs

**When to use.** Search this product's documentation for how a feature works.

**When not to.** Not a substitute for the capability catalogue when choosing an id to run.

## Operations

### `docs.search`

Search this product’s own documentation by keyword (docs/ and the capability pages) and return the first matching sections. Use it for "how does X work here"; load one capability body with capability_load when you already know its id, and never paste a whole page into the answer.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `query` | string | yes | Words or a Chinese phrase to look for. |
| `limit` | integer | no | default `3` |

- CLI: `cixi docs search <query> [--limit <limit>] --json`
- MCP tool: `docs_search`
- HTTP: `POST /api/operations/docs/search`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
