---
name: cixi-web
description: >-
  Fetch one page or search the web for material the user asked about.
---

# web

**When to use.** Fetch one page or search the web for material the user asked about.

**When not to.** Do not paste a whole page into the answer; fetch, summarize, cite.

## Operations

### `web.fetch`

Fetch one http(s) page as plain text. Use it on a link web_search returned, when the snippet is not enough; the first 20,000 characters are returned and the cut is reported.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `url` | string | yes | An http(s) URL to read. |

- CLI: `cixi web fetch <url> --json`
- MCP tool: `web_fetch`
- HTTP: `POST /api/operations/web/fetch`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `web.search`

Search the public web and return a few hits with titles, links and snippets. Use it for current facts, public rules and literature leads; never for the user’s own data (a dataset or run read is cheaper and exact). One call answers one question.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `query` | string | yes | What to search for, at most 128 characters. |
| `limit` | integer | no | default `5` |

- CLI: `cixi web search <query> [--limit <limit>] --json`
- MCP tool: `web_search`
- HTTP: `POST /api/operations/web/search`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
