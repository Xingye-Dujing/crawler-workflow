---
name: cixi-knowledge
description: >-
  Keep the user's knowledge base: search, read, write, import a produced file, delete one entry.
---

# knowledge

**When to use.** Keep the user's knowledge base: search, read, write, import a produced file, delete one entry.

**When not to.** Notes are the person’s, not the plan’s: search before writing, keep the source, and delete only on request.

## Operations

### `knowledge.delete`

Delete one knowledge entry permanently. Only when the user asked for this exact entry.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `entry_id` | string | yes | The entry id from knowledge_list or knowledge_search. |

- CLI: `cixi knowledge delete <entry_id> --json`
- MCP tool: `knowledge_delete`
- HTTP: `POST /api/operations/knowledge/delete`
- Consent: the owner must grant this exact call (`cixi approval grant <digest>`).
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `knowledge.import`

Import one produced file into the knowledge base by its document handle: text as-is, a PDF page by page, a CSV as a header summary. The answer says when it was truncated.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `handle` | string | yes |  |
| `title` | string | no |  |
| `collection_id` | string | no |  |
| `tags` | string | no |  |
| `project` | string | no |  |

- CLI: `cixi knowledge import <handle> [--title <title>] [--collection-id <collection_id>] [--tags <tags>] [--project <project>] --json`
- MCP tool: `knowledge_import`
- HTTP: `POST /api/operations/knowledge/import`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `knowledge.list`

List the user’s knowledge collections and their recent entries (no bodies).

| argument | type | required | notes |
| --- | --- | --- | --- |
| `collection_id` | string | no |  |
| `project` | string | no |  |
| `limit` | integer | no |  |

- CLI: `cixi knowledge list [--collection-id <collection_id>] [--project <project>] [--limit <limit>] --json`
- MCP tool: `knowledge_list`
- HTTP: `POST /api/operations/knowledge/list`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `knowledge.read`

Read one knowledge entry in full, with its links and attachments.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `entry_id` | string | yes | The entry id from knowledge_list or knowledge_search. |

- CLI: `cixi knowledge read <entry_id> --json`
- MCP tool: `knowledge_read`
- HTTP: `POST /api/operations/knowledge/read`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `knowledge.search`

Full-text search the user’s knowledge base; each hit carries a snippet.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `query` | string | yes |  |
| `collection_id` | string | no |  |
| `project` | string | no |  |
| `limit` | integer | no |  |

- CLI: `cixi knowledge search <query> [--collection-id <collection_id>] [--project <project>] [--limit <limit>] --json`
- MCP tool: `knowledge_search`
- HTTP: `POST /api/operations/knowledge/search`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `knowledge.write`

Save one note/excerpt/annotation to the knowledge base (update when entry_id is given). One entry is one idea; keep the source in source_kind/source_id or links.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `entry_id` | string | no |  |
| `title` | string | yes |  |
| `body_md` | string | no |  |
| `collection_id` | string | no |  |
| `tags` | string | no |  |
| `source_kind` | string | no |  |
| `source_id` | string | no |  |
| `links` | array | no |  |

- CLI: `cixi knowledge write <title> [--entry-id <entry_id>] [--body-md <body_md>] [--collection-id <collection_id>] [--tags <tags>] [--source-kind <source_kind>] [--source-id <source_id>] [--links <links>] --json`
- MCP tool: `knowledge_write`
- HTTP: `POST /api/operations/knowledge/write`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
