---
name: cixi-capability
description: >-
  Read the legal vocabulary (nodes, operators, charts, platforms) before choosing an id.
---

# capability

**When to use.** Read the legal vocabulary (nodes, operators, charts, platforms) before choosing an id.

**When not to.** Do not invent a node type, operator or chart key from memory; unknown ids are refused.

## Operations

### `capability.catalog`

List the capability documentation (level 1: id, category, one-sentence summary, when to use and when not to). Pass query to search and kind to narrow; concrete kinds are node/operator/chart/platform (tool and skill are reserved; tools and expert skills have their own registries). Load one body with capability_load before acting on a capability you are not sure about.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `kind` | string | no |  |
| `query` | string | no |  |
| `limit` | integer | no |  |

- CLI: `cixi capability catalog [--kind <kind>] [--query <query>] [--limit <limit>] --json`
- MCP tool: `capability_catalog`
- HTTP: `POST /api/operations/capability/catalog`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `capability.list`

Nodes, operators, charts and platforms this build can run.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `kind` | string | no |  |

- CLI: `cixi capability list [--kind <kind>] --json`
- MCP tool: `capability_list`
- HTTP: `POST /api/operations/capability/list`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `capability.load`

Read one capability skill in full (level 2): prerequisites, ordered steps, examples, a template JSON, the parameters re-read from the live manifest, named refusals and acceptance. Refuses an unknown id by name.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `skill_id` | string | yes |  |

- CLI: `cixi capability load <skill_id> --json`
- MCP tool: `capability_load`
- HTTP: `POST /api/operations/capability/load`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
