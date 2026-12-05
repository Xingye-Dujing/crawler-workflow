---
name: cixi-biblio
description: >-
  Turn a bibliographic export into a network table, and read which exports can be read.
---

# biblio

**When to use.** Turn a bibliographic export into a network table, and read which exports can be read.

**When not to.** Not a crawler and not a citation formatter: records come from a file the user exported.

## Operations

### `biblio.build`

Turn a bibliographic record table into one row per entity (keywords, authors, documents, journals, …) with its metrics and JSON links, stored as a dataset. `output_shape` chooses the table; `export` also files the CSV/GraphML artifacts under exports/.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `dataset_id` | string | yes | The normalized record table. |
| `params` | object | no | The biblio node parameters (entity_type, output_shape, top_n, …). |
| `title` | string | no |  |
| `export` | boolean | no | default `False` |

- CLI: `cixi biblio build <dataset_id> [--params <params>] [--title <title>] [--export] --json`
- MCP tool: `biblio_build`
- HTTP: `POST /api/operations/biblio/build`
- Refusals: `dataset.unknown`, `biblio.invalid`, `biblio.exportFailed`, `dataset.tooBig` — read the sentence, do not retry unchanged.

### `biblio.sources`

One entry per database or citation manager the importer can read, with the file extensions it accepts. Use it before asking the user which export to download.

_No arguments._

- CLI: `cixi biblio sources --json`
- MCP tool: `biblio_sources`
- HTTP: `POST /api/operations/biblio/sources`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
