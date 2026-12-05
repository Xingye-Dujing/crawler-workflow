---
name: cixi-analysis
description: >-
  Apply a cleaning/analysis pipeline to a table the product already holds.
---

# analysis

**When to use.** Apply a cleaning/analysis pipeline to a table the product already holds.

**When not to.** Do not use it to read a table — preview it first, and never hand an LLM-only op to this deterministic pipeline (it is refused by name).

## Operations

### `analysis.catalog`

Read every analysis operator the pipeline knows.

_No arguments._

- CLI: `cixi analysis catalog --json`
- MCP tool: `analysis_catalog`
- HTTP: `POST /api/operations/analysis/catalog`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
