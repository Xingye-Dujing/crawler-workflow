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

### `chart.render`

Render one registered chart type from a stored dataset: the ECharts option (or a PNG) plus the optional LaTeX figure/table. Read chart.catalog for the chart keys and the columns each one requires; a missing column is refused by name.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `dataset_id` | string | yes |  |
| `chart_type` | string | yes | A key from chart.catalog. |
| `x_field` | string | no |  |
| `y_field` | string | no |  |
| `value_field` | string | no |  |
| `title` | string | no |  |
| `engine` | string | no |  |
| `emit_latex` | boolean | no | default `True` |
| `emit_latex_table` | boolean | no | default `True` |

- CLI: `cixi chart render <dataset_id> <chart_type> [--x-field <x_field>] [--y-field <y_field>] [--value-field <value_field>] [--title <title>] [--engine <engine>] [--emit-latex] [--emit-latex-table] --json`
- MCP tool: `chart_render`
- HTTP: `POST /api/operations/chart/render`
- Refusals: `dataset.unknown`, `chart.invalid` — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
