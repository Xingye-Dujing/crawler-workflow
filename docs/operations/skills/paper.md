---
name: cixi-paper
description: >-
  Build the LaTeX/PDF paper for a finished run from the files it filed.
---

# paper

**When to use.** Build the LaTeX/PDF paper for a finished run from the files it filed.

**When not to.** Not a re-render and not a free-form document writer: only the run’s own figures and tables enter.

## Operations

### `paper.build`

Assemble and compile one LaTeX/PDF paper from a finished run: its filed figures, its three-line tables and a method section read from the saved canvas. Only what the run filed is included; a chart that filed nothing is named as missing.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `run_id` | string | yes |  |
| `title` | string | no |  |

- CLI: `cixi paper build <run_id> [--title <title>] --json`
- MCP tool: `paper_build`
- HTTP: `POST /api/operations/paper/build`
- Refusals: `run.unknown`, `paper.failed` — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
