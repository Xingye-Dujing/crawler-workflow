---
name: cixi-document
description: >-
  Read one exported file (PDF/CSV/Markdown/text) through a signed handle, metadata first.
---

# document

**When to use.** Read one exported file (PDF/CSV/Markdown/text) through a signed handle, metadata first.

**When not to.** A handle names a listed file, never a path; read a PDF page by page and say when the text was truncated.

## Operations

### `document.meta`

Read one document handle’s name, kind, MIME type and size before reading its text.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `handle` | string | yes | A handle from export_list. |

- CLI: `cixi document meta <handle> --json`
- MCP tool: `document_meta`
- HTTP: `POST /api/operations/document/meta`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `document.read`

Read a bounded text extraction of one document: raw text for CSV/MD/TXT/JSON, page by page for a PDF. The answer says truncated and, for a PDF, next_page.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `handle` | string | yes |  |
| `page` | integer | no | First PDF page, 1-based. |
| `limit` | integer | no | Character cap; the server applies its own ceiling. |

- CLI: `cixi document read <handle> [--page <page>] [--limit <limit>] --json`
- MCP tool: `document_read`
- HTTP: `POST /api/operations/document/read`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
