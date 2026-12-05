---
name: cixi-codebook
description: >-
  Apply a coding book's labels to a table the user has reviewed.
---

# codebook

**When to use.** Apply a coding book's labels to a table the user has reviewed.

**When not to.** Not a free rewrite: it replaces coding columns, so the owner must consent to the call.

## Operations

### `codebook.apply`

Save an edited qualitative codebook as a new version, then rerun the coding node from the run.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `codebook` | object | yes |  |

- CLI: `cixi codebook apply [--codebook <codebook>] --json`
- MCP tool: `codebook_apply`
- HTTP: `POST /api/operations/codebook/apply`
- Consent: the owner must grant this exact call (`cixi approval grant <digest>`).
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
