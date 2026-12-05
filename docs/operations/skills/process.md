---
name: cixi-process
description: >-
  Read the text-processing operations and the switches they accept.
---

# process

**When to use.** Read the text-processing operations and the switches they accept.

**When not to.** The catalogue is vocabulary, not execution; a run needs a canvas or analysis step.

## Operations

### `process.catalog`

Read every process operation and its allowed switches — including significance/sig_method (ttest, anova, mannwhitney, kruskal, chisquare) — from the same registry the run gate uses.

_No arguments._

- CLI: `cixi process catalog --json`
- MCP tool: `process_catalog`
- HTTP: `POST /api/operations/process/catalog`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
