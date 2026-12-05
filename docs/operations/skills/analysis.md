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

### `analysis.run`

Apply a deterministic cleaning/analysis pipeline to a stored dataset and store the result as a new dataset. A model-backed step is refused by name: those need a workflow run.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `dataset_id` | string | yes | The table to clean. |
| `steps` | array | yes | Ordered steps, each {op, params}; see analysis.catalog for the ops. |
| `name` | string | no | Name for the result dataset. |

- CLI: `cixi analysis run <dataset_id> [--steps <steps>] [--name <name>] --json`
- MCP tool: `analysis_run`
- HTTP: `POST /api/operations/analysis/run`
- Refusals: `dataset.unknown`, `analysis.stepsInvalid`, `analysis.needsWorkflow`, `analysis.invalid` — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
