---
name: cixi-node_result
description: >-
  Adopt a stored run's node rows over the open canvas.
---

# node_result

**When to use.** Adopt a stored run's node rows over the open canvas.

**When not to.** Destroys what the canvas holds now: ask the owner before applying a stored result.

## Operations

### `node_result.apply`

Confirm an edited result from a node-created AI conversation and make it available to rerun_node. Use only after the user agrees to the edited content.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `run_id` | string | yes |  |
| `node_id` | string | yes |  |
| `result` | any | yes |  |

- CLI: `cixi node_result apply <run_id> <node_id> <result> --json`
- MCP tool: `node_result_apply`
- HTTP: `POST /api/operations/node_result/apply`
- Consent: the owner must grant this exact call (`cixi approval grant <digest>`).
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
