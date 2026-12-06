---
name: cixi-scholar
description: >-
  Search the scholarly indices into this product’s bibliographic table, and save the rows as a dataset.
---

# scholar

**When to use.** Search the scholarly indices into this product’s bibliographic table, and save the rows as a dataset.

**When not to.** Metadata, not full text; 知网 needs the user’s saved login, and a saved table is reproducible only because the query is re-run rather than accepted from the caller.

## Operations

### `scholar.collect`

Run a literature search again and SAVE its rows as a dataset (题名/作者/来源期刊/年份/摘要/DOI/格式 …), so the bibliometric node and the analysis pipeline can read it. Use it when the user asked for a table or a review corpus. It re-runs the query rather than accepting rows, so a repetition produces the same table; it writes one dataset and deletes nothing.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `query` | string | yes | A topic, a title or a DOI. |
| `sources` | array | no |  |
| `limit` | integer | no | default `50` |
| `year_from` | integer | no |  |
| `name` | string | no | Dataset name; defaults to the query. |

- CLI: `cixi scholar collect <query> [--sources <sources>] [--limit <limit>] [--year-from <year_from>] [--name <name>] --json`
- MCP tool: `scholar_collect`
- HTTP: `POST /api/operations/scholar/collect`
- Consent: the owner must grant this exact call (`cixi approval grant <digest>`).
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `scholar.search`

Search the scholarly indices (OpenAlex, Crossref, arXiv, PubMed; 知网 only when you name it and the user has a saved login) and return bibliographic rows in this product’s own columns: title, authors, venue, year, DOI, abstract, citations. A DOI or a paper title works as the query. Metadata only: it never downloads a PDF, and an abstract the index lacks stays blank.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `query` | string | yes | A topic, a title or a DOI, at most 200 characters. |
| `sources` | array | no | Ids: openalex, crossref, arxiv, pubmed, cnki. Omit for the keyless four. |
| `limit` | integer | no | default `10` |
| `year_from` | integer | no | Drop known earlier years. |

- CLI: `cixi scholar search <query> [--sources <sources>] [--limit <limit>] [--year-from <year_from>] --json`
- MCP tool: `scholar_search`
- HTTP: `POST /api/operations/scholar/search`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
