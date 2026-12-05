---
name: cixi-report
description: >-
  Render the self-contained HTML report for a finished run.
---

# report

**When to use.** Render the self-contained HTML report for a finished run.

**When not to.** The model-written conclusion is a panel action; this surface refuses it rather than inventing one.

## Operations

### `report.render`

Build the self-contained HTML report for a finished run: its stored node tables, the figures it filed and the optional options the panel offers. The model-written conclusion is refused by name here — it needs a provider key and stays in the panel.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `run_id` | string | yes |  |
| `title` | string | no |  |
| `options` | object | no | The panel’s report options object. |
| `include_conclusion` | boolean | no | Refused by name when true: no model calls from this surface. · default `False` |

- CLI: `cixi report render <run_id> [--title <title>] [--options <options>] [--include-conclusion] --json`
- MCP tool: `report_render`
- HTTP: `POST /api/operations/report/render`
- Refusals: `run.unknown`, `report.noData`, `report.invalid`, `report.conclusionUnavailable` — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
