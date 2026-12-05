---
name: cixi-app
description: >-
  Read the application error log when a run or the page failed.
---

# app

**When to use.** Read the application error log when a run or the page failed.

**When not to.** Do not treat a log line as the answer to a data question.

## Operations

### `app.errors`

Read the app’s own feedback: the backend log tail and the most recent failed/partial runs with their node errors and console lines. Use it before diagnosing or re-proposing.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `lines` | integer | no |  |

- CLI: `cixi app errors [--lines <lines>] --json`
- MCP tool: `app_errors`
- HTTP: `POST /api/operations/app/errors`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
