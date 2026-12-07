# Operations

Generated from the operation registry by `tools/gen_operations.py` — do not edit by hand.
One declaration (`backend/capabilities_kernel/operations.py`) is projected here as an HTTP API,
typed stubs and the teaching pages a host installs. The CLI (`cixi`) and MCP serve the same
verbs and the same argument schemas.

## Documents

- [OpenAPI 3.1](openapi.json) — every operation as `POST /api/operations/<group>/<verb>`.
- [Python types](sdk/cixi_operations.pyi) — one `TypedDict` per operation.
- [TypeScript types](sdk/cixi-operations.d.ts) — one interface per operation.
- [Capability coverage](coverage.md) — every declared node, operator, chart, platform and
  document family, with the operation that reaches it.

## Skills by group

| group | operations | page |
| --- | --- | --- |
| `analysis` | 2 | [skill](skills/analysis.md) |
| `app` | 1 | [skill](skills/app.md) |
| `biblio` | 2 | [skill](skills/biblio.md) |
| `browser` | 6 | [skill](skills/browser.md) |
| `canvas` | 5 | [skill](skills/canvas.md) |
| `capability` | 3 | [skill](skills/capability.md) |
| `catbus` | 1 | [skill](skills/catbus.md) |
| `chart` | 2 | [skill](skills/chart.md) |
| `code` | 2 | [skill](skills/code.md) |
| `codebook` | 1 | [skill](skills/codebook.md) |
| `coverage` | 1 | [skill](skills/coverage.md) |
| `dataset` | 8 | [skill](skills/dataset.md) |
| `docs` | 1 | [skill](skills/docs.md) |
| `document` | 2 | [skill](skills/document.md) |
| `export` | 2 | [skill](skills/export.md) |
| `git` | 16 | [skill](skills/git.md) |
| `knowledge` | 6 | [skill](skills/knowledge.md) |
| `model` | 3 | [skill](skills/model.md) |
| `node_result` | 1 | [skill](skills/node_result.md) |
| `operation` | 1 | [skill](skills/operation.md) |
| `panel` | 3 | [skill](skills/panel.md) |
| `paper` | 1 | [skill](skills/paper.md) |
| `process` | 1 | [skill](skills/process.md) |
| `project` | 9 | [skill](skills/project.md) |
| `python` | 7 | [skill](skills/python.md) |
| `report` | 1 | [skill](skills/report.md) |
| `run` | 6 | [skill](skills/run.md) |
| `scholar` | 2 | [skill](skills/scholar.md) |
| `term` | 1 | [skill](skills/term.md) |
| `todo` | 5 | [skill](skills/todo.md) |
| `web` | 2 | [skill](skills/web.md) |
| `workflow` | 13 | [skill](skills/workflow.md) |
| `workspace` | 1 | [skill](skills/workspace.md) |

The server answers `GET /api/operations` with the catalogue and
`GET /api/operations/openapi.json` with the document above, so a hosted client can import it
directly. A local client can run `cixi ops --json` instead.
