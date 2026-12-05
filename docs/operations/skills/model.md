---
name: cixi-model
description: >-
  Run the local model services (inference, rerank, catalogue) on text the user supplied.
---

# model

**When to use.** Run the local model services (inference, rerank, catalogue) on text the user supplied.

**When not to.** Do not call a hosted model through it; keys stay in the client, not in a tool argument.

## Operations

### `model.catalog`

Read the registered local models: task, labels, output columns, measured quality and speed, licence, and whether THIS machine can run each one. Call this before choosing a model. Never use it to run inference; call model_infer once a model is chosen.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `task` | string | no | Optional task or family to narrow the list, e.g. sentiment or embedding. |

- CLI: `cixi model catalog [--task <task>] --json`
- MCP tool: `model_catalog`
- HTTP: `POST /api/operations/model/catalog`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `model.infer`

Run ONE local model on up to 200 rows of a dataset (or inline rows). Read-only: no dataset, run or canvas is written. Returns a label distribution and a small sample, not the whole table.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `model_id` | string | yes | A model id from models_catalog. |
| `dataset_id` | string | no |  |
| `rows` | array | no |  |
| `column` | string | yes | The text column to read. |
| `limit` | integer | no | Max rows to read; hard cap 200. |
| `sample_rows` | integer | no |  |

- CLI: `cixi model infer <model_id> <column> [--dataset-id <dataset_id>] [--rows <rows>] [--limit <limit>] [--sample-rows <sample_rows>] --json`
- MCP tool: `model_infer`
- HTTP: `POST /api/operations/model/infer`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `model.rerank`

Order up to 50 candidate strings by how well a small cross-encoder matches one query. Use it after a coarse retrieval, not on a whole table.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `query` | string | yes |  |
| `candidates` | array | yes |  |
| `model` | string | no |  |
| `top_k` | integer | no |  |

- CLI: `cixi model rerank <query> [--candidates <candidates>] [--model <model>] [--top-k <top_k>] --json`
- MCP tool: `model_rerank`
- HTTP: `POST /api/operations/model/rerank`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
