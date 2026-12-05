---
name: cixi-operation
description: >-
  Read the audit ledger of what a host or the CLI changed.
---

# operation

**When to use.** Read the audit ledger of what a host or the CLI changed.

**When not to.** Read-only history: it is not a way to undo a call.

## Operations

### `operation.audit`

Newest first: what a host or the CLI changed, when, for which account and with which arguments (secrets redacted). Use it to answer "what did that agent do?" after the fact.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `limit` | integer | no | default `50` |
| `operation` | string | no |  |
| `caller` | string | no |  |

- CLI: `cixi operation audit [--limit <limit>] [--operation <operation>] [--caller <caller>] --json`
- MCP tool: `operation_audit`
- HTTP: `POST /api/operations/operation/audit`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
