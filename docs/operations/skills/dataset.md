---
name: cixi-dataset
description: >-
  Import, inspect, page and export tables that the product stores.
---

# dataset

**When to use.** Import, inspect, page and export tables that the product stores.

**When not to.** Do not pull a whole table into context; preview, then page or query.

## Operations

### `dataset.list`

List the saved datasets in this account, newest first with id and name. Read this to find an id; do not guess one, and never use it instead of dataset_profile when the question is about columns. Never use it to answer a count, sum, mean or any other number about the rows: that is dataset_query.

_No arguments._

- CLI: `cixi dataset list --json`
- MCP tool: `dataset_list`
- HTTP: `POST /api/operations/dataset/list`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `dataset.page`

Read a bounded page of a dataset when a peek is not enough. The page budget is a setting; says has_more.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `dataset_id` | string | no |  |
| `offset` | integer | no |  |
| `limit` | integer | no |  |
| `columns` | array | no |  |
| `width` | integer | no |  |

- CLI: `cixi dataset page [--dataset-id <dataset_id>] [--offset <offset>] [--limit <limit>] [--columns <columns>] [--width <width>] --json`
- MCP tool: `dataset_page`
- HTTP: `POST /api/operations/dataset/page`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `dataset.peek`

Cheapest look at a table: column names/dtypes and a few rows (default 5, cells capped). Use this first; escalate to dataset_page or a Python script only when the answer needs it.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `dataset_id` | string | no |  |
| `columns` | array | no |  |
| `rows` | integer | no |  |
| `width` | integer | no |  |

- CLI: `cixi dataset peek [--dataset-id <dataset_id>] [--columns <columns>] [--rows <rows>] [--width <width>] --json`
- MCP tool: `dataset_peek`
- HTTP: `POST /api/operations/dataset/peek`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `dataset.preview`

Columns, row count and the first rows. Use before any heavier read.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `dataset_id` | string | yes |  |
| `rows` | integer | no | default `5` |

- CLI: `cixi dataset preview <dataset_id> [--rows <rows>] --json`
- MCP tool: `dataset_preview`
- HTTP: `POST /api/operations/dataset/preview`
- Refusals: `dataset.unknown` — read the sentence, do not retry unchanged.

### `dataset.profile`

Read a dataset schema: row count, dtypes, missing values and samples. Never returns the whole table.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `dataset_id` | string | no |  |

- CLI: `cixi dataset profile [--dataset-id <dataset_id>] --json`
- MCP tool: `dataset_profile`
- HTTP: `POST /api/operations/dataset/profile`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `dataset.query`

Answer an EXACT quantitative question about a dataset with one bounded read-only aggregation: count / sum / mean / median / min / max / std / nunique / value_counts / groupby / filter. Every result is capped and a missing column or unknown op is refused by name. Use this instead of guessing a number from the five rows dataset_peek shows.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `dataset_id` | string | no |  |
| `op` | string | yes |  |
| `columns` | array | no |  |
| `by` | array | no |  |
| `agg` | string | no |  |
| `where` | object | no | Optional filter: {column, op: eq\|ne\|gt\|gte\|lt\|lte\|contains, value}. |
| `limit` | integer | no |  |
| `width` | integer | no |  |

- CLI: `cixi dataset query <op> [--dataset-id <dataset_id>] [--columns <columns>] [--by <by>] [--agg <agg>] [--where <where>] [--limit <limit>] [--width <width>] --json`
- MCP tool: `dataset_query`
- HTTP: `POST /api/operations/dataset/query`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `dataset.request_access`

Ask the user to authorize reading rows of this dataset in this conversation. dataset_page, dataset_sample and a filtered dataset_query need this grant; dataset_peek stays free (five rows). rows=0 asks for all rows. The user sees an approval card with this dataset and row budget before anything is granted.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `dataset_id` | string | yes |  |
| `rows` | integer | no | Maximum rows to read in this conversation; 0 = all rows. |
| `reason` | string | no | Why the rows are needed. |

- CLI: `cixi dataset request_access <dataset_id> [--rows <rows>] [--reason <reason>] --json`
- MCP tool: `dataset_request_access`
- HTTP: `POST /api/operations/dataset/request_access`
- Consent: the owner must grant this exact call (`cixi approval grant <digest>`).
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `dataset.sample`

Read a bounded page from a dataset. The account page budget is a setting; prefer dataset_peek unless you need a specific page.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `dataset_id` | string | no |  |
| `limit` | integer | no |  |
| `columns` | array | no |  |
| `offset` | integer | no |  |

- CLI: `cixi dataset sample [--dataset-id <dataset_id>] [--limit <limit>] [--columns <columns>] [--offset <offset>] --json`
- MCP tool: `dataset_sample`
- HTTP: `POST /api/operations/dataset/sample`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
