---
name: cixi-catbus
description: >-
  Check the second crawl backend (Node adapter and CLI) before deciding how to crawl.
---

# catbus

**When to use.** Check the second crawl backend (Node adapter and CLI) before deciding how to crawl.

**When not to.** Do not install anything on the strength of this answer; report the named reason first.

## Operations

### `catbus.status`

Detect the local CatBus toolchain read-only: the 采析绘 adapter (Node + capabilities) and the global catbus CLI. Call this before deciding how to crawl; it never installs anything.

_No arguments._

- CLI: `cixi catbus status --json`
- MCP tool: `catbus_status`
- HTTP: `POST /api/operations/catbus/status`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
