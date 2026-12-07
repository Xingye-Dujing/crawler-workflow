---
name: cixi-panel
description: >-
  Inspect or change which UI panels this account shows, and dump where each layout field came from.
---

# panel

**When to use.** Inspect or change which UI panels this account shows, and dump where each layout field came from.

**When not to.** It changes the workspace’s layout, not what a panel can do: disabling one withdraws its capability.

## Operations

### `panel.dump`

Every layout field with the layer that supplied it (builtin/account/project).

_No arguments._

- CLI: `cixi panel dump --json`
- MCP tool: `panel_dump`
- HTTP: `POST /api/operations/panel/dump`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `panel.list`

The boot map one host draws: id, title, owner, enabled/withheld and health.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `host` | string | no |  |

- CLI: `cixi panel list [--host <host>] --json`
- MCP tool: `panel_list`
- HTTP: `POST /api/operations/panel/list`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `panel.set`

Set this account’s profile, hidden ids, order or active panel.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `profile` | string | no |  |
| `hidden` | array | no |  |
| `order` | object | no |  |
| `active` | string | no |  |

- CLI: `cixi panel set [--profile <profile>] [--hidden <hidden>] [--order <order>] [--active <active>] --json`
- MCP tool: `panel_set`
- HTTP: `POST /api/operations/panel/set`
- Refusals: `panel.layout`, `panel.nothingToSet` — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
