---
name: cixi-chart
description: >-
  Render a registered chart from a dataset, and read which columns each chart requires.
---

# chart

**When to use.** Render a registered chart from a dataset, and read which columns each chart requires.

**When not to.** Do not guess column names: read the chart contract, and prefer preview before a render.

## Operations

### `chart.catalog`

Read the chart registry and each chart’s required columns.

_No arguments._

- CLI: `cixi chart catalog --json`
- MCP tool: `chart_catalog`
- HTTP: `POST /api/operations/chart/catalog`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
