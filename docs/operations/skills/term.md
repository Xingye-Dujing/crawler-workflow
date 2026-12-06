---
name: cixi-term
description: >-
  Look a professional term up and return its definitions with the URL to cite.
---

# term

**When to use.** Look a professional term up and return its definitions with the URL to cite.

**When not to.** Community definitions, not this project’s own vocabulary; and the overlap number measures wording, not truth.

## Operations

### `term.lookup`

Look a professional term up and return its definition from each source with the URL to cite (百度百科 and 中文维基百科 by default; wikipedia_en when the Chinese article is thin). Read both before repeating one — similarity measures wording overlap only. Not this project’s own vocabulary; use capability_catalog for that.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `term` | string | yes | The term, at most 120 characters. |
| `sources` | array | no | Ids: baike, wikipedia_zh, wikipedia_en. Omit for the Chinese pair. |

- CLI: `cixi term lookup <term> [--sources <sources>] --json`
- MCP tool: `term_lookup`
- HTTP: `POST /api/operations/term/lookup`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
