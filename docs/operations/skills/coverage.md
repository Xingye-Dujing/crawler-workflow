---
name: cixi-coverage
description: >-
  Check which capabilities have an AI entry and which are product gaps.
---

# coverage

**When to use.** Check which capabilities have an AI entry and which are product gaps.

**When not to.** Do not read a gap as a broken tool: it names a capability no entry reaches yet.

## Operations

### `coverage.read`

Read the generated capability→AI-entry matrix: workflow nodes, platform modes, analysis operators, chart types and tools, each with the entry that reaches it and any gap.

_No arguments._

- CLI: `cixi coverage read --json`
- MCP tool: `coverage_read`
- HTTP: `POST /api/operations/coverage/read`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
