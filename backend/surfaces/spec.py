"""The operation registry rendered as documents: OpenAPI 3.1, typed stubs, one SKILL.md per group.

An operation is declared once (``capabilities_kernel/operations.py``); the MCP and CLI projections
are code, and these three are text. Keeping the rendering here means a new operation reaches the
HTTP API, an SDK's types and the host skills in the same commit that registers it — none of them
carries a second description of an argument or a refusal.

The text is generated, never edited: ``tools/gen_operations.py`` writes ``docs/operations/`` and
``tests/unit/operations/test_operation_projection.py`` refuses a stale page. Only the group guidance
(``GROUP_GUIDANCE``) is hand-written, because "when to use this group" is a teaching decision no
operation field answers; a group without an entry fails that test rather than shipping a blank page.
"""

from __future__ import annotations

import json
from typing import Any

from capabilities_kernel import operations

#: (when to use, when not to) for every operation group. A new group must state it: a generated
#: skill whose introduction is empty teaches nothing, and silence would look like a decision.
GROUP_GUIDANCE: dict[str, tuple[str, str]] = {
    'analysis': (
        'Apply a cleaning/analysis pipeline to a table the product already holds.',
        'Do not use it to read a table — preview it first, and never hand an LLM-only op to this '
        'deterministic pipeline (it is refused by name).',
    ),
    'app': (
        'Read the application error log when a run or the page failed.',
        'Do not treat a log line as the answer to a data question.',
    ),
    'biblio': (
        'Turn a bibliographic export into a network table, and read which exports can be read.',
        'Not a crawler and not a citation formatter: records come from a file the user exported.',
    ),
    'browser': (
        'Search the public web and read one page in this machine’s real Chrome, with a screenshot the user can open.',
        'Not a crawler and not a way around a login wall: it reads what a person sees, one page at a '
        'time, and refuses a private address or a captcha by name.',
    ),
    'canvas': (
        'Edit one node or wire at a time on the open canvas.',
        'Do not rewrite the whole graph with these verbs; use workflow.update for a full draft.',
    ),
    'capability': (
        'Read the legal vocabulary (nodes, operators, charts, platforms) before choosing an id.',
        'Do not invent a node type, operator or chart key from memory; unknown ids are refused.',
    ),
    'catbus': (
        'Check the second crawl backend (Node adapter and CLI) before deciding how to crawl.',
        'Do not install anything on the strength of this answer; report the named reason first.',
    ),
    'chart': (
        'Render a registered chart from a dataset, and read which columns each chart requires.',
        'Do not guess column names: read the chart contract, and prefer preview before a render.',
    ),
    'code': (
        "Read this product's own source when the user asks how something is implemented.",
        'Do not use it to read user data or to run code; it is a read-only source browser.',
    ),
    'codebook': (
        "Apply a coding book's labels to a table the user has reviewed.",
        'Not a free rewrite: it replaces coding columns, so the owner must consent to the call.',
    ),
    'coverage': (
        'Check which capabilities have an AI entry and which are product gaps.',
        'Do not read a gap as a broken tool: it names a capability no entry reaches yet.',
    ),
    'dataset': (
        'Import, inspect, page and export tables that the product stores.',
        'Do not pull a whole table into context; preview, then page or query.',
    ),
    'docs': (
        "Search this product's documentation for how a feature works.",
        'Not a substitute for the capability catalogue when choosing an id to run.',
    ),
    'document': (
        'Read one exported file (PDF/CSV/Markdown/text) through a signed handle, metadata first.',
        'A handle names a listed file, never a path; read a PDF page by page and say when the text was truncated.',
    ),
    'todo': (
        "Keep the user's own todo list: list, add, edit, finish or delete one item.",
        'It is not the per-turn plan: never reorder or bulk-delete, and deleting one is irreversible.',
    ),
    'knowledge': (
        "Keep the user's knowledge base: search, read, write, import a produced file, delete one entry.",
        'Notes are the person’s, not the plan’s: search before writing, keep the source, and delete only on request.',
    ),
    'git': (
        'Read and change the project’s git repository: status, diff, stage, commit, branches, pull/push.',
        'Writes are real: show the command first, never force/clean/reset, and push or discard only with consent.',
    ),
    'panel': (
        'Inspect or change which UI panels this account shows, and dump where each layout field came from.',
        'It changes the workspace’s layout, not what a panel can do: disabling one withdraws its capability.',
    ),
    'export': (
        'List or delete deliverables the product wrote into the export folder.',
        "Deleting is irreversible: it needs the owner's consent and is never a cleanup shortcut.",
    ),
    'model': (
        'Run the local model services (inference, rerank, catalogue) on text the user supplied.',
        'Do not call a hosted model through it; keys stay in the client, not in a tool argument.',
    ),
    'node_result': (
        "Adopt a stored run's node rows over the open canvas.",
        'Destroys what the canvas holds now: ask the owner before applying a stored result.',
    ),
    'operation': (
        'Read the audit ledger of what a host or the CLI changed.',
        'Read-only history: it is not a way to undo a call.',
    ),
    'paper': (
        'Build the LaTeX/PDF paper for a finished run from the files it filed.',
        'Not a re-render and not a free-form document writer: only the run’s own figures and tables enter.',
    ),
    'process': (
        'Read the text-processing operations and the switches they accept.',
        'The catalogue is vocabulary, not execution; a run needs a canvas or analysis step.',
    ),
    'project': (
        'Open, close, inspect or restrict a project directory, and read/write its workflow files.',
        "A project's agent boundary is the owner's decision; a host cannot lift or rewrite it.",
    ),
    'python': (
        "Keep and run Python scripts in the product's own script library (local only).",
        'Not a sandbox and not a way to reach the network: say so before running untrusted code.',
    ),
    'report': (
        'Render the self-contained HTML report for a finished run.',
        'The model-written conclusion is a panel action; this surface refuses it rather than inventing one.',
    ),
    'run': (
        'Inspect, stop or rerun parts of a run, and read its console.',
        "Rerunning a node drops its rows: it spends real work and needs the owner's consent.",
    ),
    'scholar': (
        'Search the scholarly indices into this product’s bibliographic table, and save the rows as a dataset.',
        'Metadata, not full text; 知网 needs the user’s saved login, and a saved table is reproducible only '
        'because the query is re-run rather than accepted from the caller.',
    ),
    'term': (
        'Look a professional term up and return its definitions with the URL to cite.',
        'Community definitions, not this project’s own vocabulary; and the overlap number measures wording, not truth.',
    ),
    'web': (
        'Fetch one page or search the web for material the user asked about.',
        'Do not paste a whole page into the answer; fetch, summarize, cite.',
    ),
    'workflow': (
        'Read, validate, run or replace a saved workflow, and edit the open canvas file.',
        'Running spends accounts and time; validate first and let the owner consent to a run.',
    ),
    'workspace': (
        'Import a local table file or run one whitelisted program on this machine.',
        'Machine-level: refused by name on a hosted account, and never a general shell.',
    ),
}

_HTTP_REFUSAL = {
    'schema': {
        'type': 'object',
        'required': ['ok', 'error'],
        'properties': {
            'ok': {'const': False},
            'error': {
                'type': 'object',
                'required': ['code', 'message'],
                'properties': {
                    'code': {'type': 'string', 'description': 'Stable refusal code (e.g. dataset.unknown).'},
                    'message': {'type': 'string', 'description': 'One readable sentence for the caller.'},
                },
            },
        },
    },
}


def _public_operations(surface: str) -> list[operations.Operation]:
    return [operation for operation in operations.all_operations() if surface in operation.surface]


def _path(operation: operations.Operation) -> str:
    return f'/api/operations/{operation.group}/{operation.verb}'


def _error_response(description: str) -> dict:
    return {
        'description': description,
        'content': {'application/json': {'schema': {'$ref': '#/components/schemas/OperationError'}}},
    }


def _result_response(operation: operations.Operation) -> dict:
    return {
        'description': 'The operation result, under one envelope.',
        'content': {
            'application/json': {
                'schema': {
                    'type': 'object',
                    'required': ['ok', 'result'],
                    'properties': {
                        'ok': {'const': True},
                        'result': operation.output_schema or {'type': 'object'},
                    },
                }
            }
        },
    }


def _path_item(operation: operations.Operation) -> dict:
    post = {
        'operationId': operation.id,
        'summary': operation.title,
        'description': operation.description,
        'tags': [operation.group],
        'requestBody': {
            'required': True,
            'content': {'application/json': {'schema': operation.tool()['inputSchema']}},
        },
        'responses': {
            '200': _result_response(operation),
            '400': _error_response('A named refusal: bad arguments or a domain rule.'),
            '403': _error_response("The project's agent boundary refuses this group, or a grant is missing."),
            '404': _error_response('The addressed dataset, run or workflow does not exist.'),
            '409': _error_response('A human must consent to this call, or the project is busy.'),
            '500': _error_response('The handler failed; the message names the reason.'),
        },
        'x-cixi-annotations': dict(operation.annotations),
        'x-cixi-permissions': list(operation.permissions),
        'x-cixi-errors': list(operation.errors),
        'x-cixi-approval': operation.approval,
        'x-cixi-dry-run': operation.dry_run,
    }
    if operation.approval:
        post['description'] = (
            operation.description
            + " Requires the owner's consent for this exact call: the first answer is 409 approval.required "
            'with the digest to grant on this machine (`cixi approval grant <digest>`).'
        )
    return {'post': post}


def openapi(server: str = '') -> dict:
    """The OpenAPI 3.1 document for every operation that declares the ``openapi`` surface."""
    paths: dict[str, dict] = {
        '/api/operations': {
            'get': {
                'operationId': 'operations.catalog',
                'summary': 'List the operation catalogue',
                'description': 'Every public operation: id, schema, annotations, errors and surfaces.',
                'tags': ['operation'],
                'responses': {
                    '200': {
                        'description': 'The catalogue the CLI prints with `cixi ops`.',
                        'content': {
                            'application/json': {
                                'schema': {
                                    'type': 'object',
                                    'required': ['ok', 'operations'],
                                    'properties': {
                                        'ok': {'const': True},
                                        'operations': {'type': 'array', 'items': {'type': 'object'}},
                                    },
                                }
                            }
                        },
                    }
                },
            }
        }
    }
    for operation in _public_operations('openapi'):
        paths[_path(operation)] = _path_item(operation)
    document = {
        'openapi': '3.1.0',
        'info': {
            'title': '采析绘 operations',
            'version': '1.0.0',
            'description': (
                'Generated from the operation registry by tools/gen_operations.py. One declaration serves MCP, '
                'the CLI and this HTTP surface: the names, argument schemas and refusal codes are the same.'
            ),
        },
        'paths': paths,
        'components': {'schemas': {'OperationError': _HTTP_REFUSAL['schema']}},
    }
    if server:
        document['servers'] = [{'url': server}]
    return document


# ─── SDK types ──────────────────────────────────────────────────────────────


def _literal(values: list) -> str:
    return ', '.join(repr(value) for value in values)


def _py_type(schema: Any) -> str:
    """One JSON Schema fragment as a Python type annotation (nested objects widen to a mapping)."""
    if not isinstance(schema, dict):
        return 'Any'
    kind = schema.get('type')
    if isinstance(kind, list):
        return ' | '.join(_py_type({**schema, 'type': item}) for item in kind)
    enum = schema.get('enum')
    if isinstance(enum, list) and enum:
        return f'Literal[{_literal(enum)}]'
    if kind == 'string':
        return 'str'
    if kind == 'integer':
        return 'int'
    if kind == 'number':
        return 'float'
    if kind == 'boolean':
        return 'bool'
    if kind == 'array':
        return f'list[{_py_type(schema.get("items"))}]'
    if kind == 'object':
        return 'dict[str, Any]'
    if kind == 'null':
        return 'None'
    return 'Any'


def _class_name(operation_id: str) -> str:
    return ''.join(part.capitalize() for part in operation_id.replace('-', '_').split('.')) + 'Args'


def python_stub() -> str:
    """A ``.pyi`` describing every operation's arguments and the stable id union."""
    uses_required = any(operation.input_schema.get('required') for operation in operations.all_operations())
    lines = [
        '"""Generated from the operation registry by tools/gen_operations.py — do not edit."""',
        '',
        'from typing import Any, Literal, TypedDict',
    ]
    if uses_required:
        lines.append('from typing import Required')
    lines += ['', 'CixiOperationId = Literal[']
    ids = [operation.id for operation in operations.all_operations()]
    lines += [f'    {operation_id!r},' for operation_id in ids]
    lines += [']', '']
    for operation in operations.all_operations():
        properties = operation.input_schema.get('properties') or {}
        required = set(operation.input_schema.get('required') or ())
        lines.append(f'class {_class_name(operation.id)}(TypedDict, total=False):')
        if not properties:
            lines.append('    pass')
        for name, schema in properties.items():
            annotation = _py_type(schema)
            if name in required:
                annotation = f'Required[{annotation}]'
            lines.append(f'    {name}: {annotation}')
        lines.append('')
    return '\n'.join(lines).rstrip() + '\n'


def _ts_type(schema: Any) -> str:
    if not isinstance(schema, dict):
        return 'unknown'
    kind = schema.get('type')
    if isinstance(kind, list):
        return ' | '.join(_ts_type({**schema, 'type': item}) for item in kind)
    enum = schema.get('enum')
    if isinstance(enum, list) and enum:
        return ' | '.join(json.dumps(value, ensure_ascii=False) for value in enum)
    if kind == 'string':
        return 'string'
    if kind in ('integer', 'number'):
        return 'number'
    if kind == 'boolean':
        return 'boolean'
    if kind == 'null':
        return 'null'
    if kind == 'array':
        return f'Array<{_ts_type(schema.get("items"))}>'
    if kind == 'object':
        properties = schema.get('properties')
        if not isinstance(properties, dict) or not properties:
            return 'Record<string, unknown>'
        required = set(schema.get('required') or ())
        fields = '; '.join(
            f'{name}{"" if name in required else "?"}: {_ts_type(subschema)}' for name, subschema in properties.items()
        )
        if schema.get('additionalProperties'):
            fields = f'{fields}; [key: string]: unknown'
        return '{ ' + fields + ' }'
    return 'unknown'


def typescript() -> str:
    """A ``.d.ts`` describing every operation's arguments and the stable id union."""
    lines = [
        '// Generated from the operation registry by tools/gen_operations.py — do not edit.',
        '',
        'export type CixiOperationId =',
    ]
    ids = [operation.id for operation in operations.all_operations()]
    lines += [f"  | '{operation_id}'" for operation_id in ids]
    lines.append(';')
    lines.append('')
    for operation in operations.all_operations():
        properties = operation.input_schema.get('properties') or {}
        required = set(operation.input_schema.get('required') or ())
        lines.append(f'export interface {_class_name(operation.id)[:-4]}Args {{')
        for name, schema in properties.items():
            optional = '' if name in required else '?'
            description = str(schema.get('description') or '').replace('*/', '* /')
            if description:
                lines.append(f'  /** {description} */')
            lines.append(f'  {name}{optional}: {_ts_type(schema)};')
        lines.append('}')
        lines.append('')
    return '\n'.join(lines).rstrip() + '\n'


# ─── Skill pages ────────────────────────────────────────────────────────────


def _escape_cell(text: str) -> str:
    return str(text or '').replace('|', '\\|').replace('\n', ' ').strip()


def _cli_usage(operation: operations.Operation) -> str:
    """The CLI call a reader can copy: required strings are positional, everything else a flag."""
    required = set(operation.input_schema.get('required') or ())
    parts = ['cixi', operation.group, operation.verb]
    for name, schema in (operation.input_schema.get('properties') or {}).items():
        if name in required and str(schema.get('type') or 'string') == 'string':
            parts.append(f'<{name}>')
    for name, schema in (operation.input_schema.get('properties') or {}).items():
        positional = name in required and str(schema.get('type') or 'string') == 'string'
        if positional:
            continue
        flag = name.replace('_', '-')
        if str(schema.get('type')) == 'boolean':
            parts.append(f'[--{flag}]')
        else:
            parts.append(f'[--{flag} <{name}>]')
    parts.append('--json')
    return ' '.join(parts)


def _skill(group: str) -> str:
    guidance = GROUP_GUIDANCE[group]
    rows = [operation for operation in operations.all_operations() if operation.group == group]
    rows.sort(key=lambda operation: operation.id)
    lines = [
        '---',
        f'name: cixi-{group}',
        'description: >-',
        f'  {guidance[0]}',
        '---',
        '',
        f'# {group}',
        '',
        f'**When to use.** {guidance[0]}',
        '',
        f'**When not to.** {guidance[1]}',
        '',
        '## Operations',
        '',
    ]
    for operation in rows:
        lines += [f'### `{operation.id}`', '', operation.description.strip(), '']
        properties = operation.input_schema.get('properties') or {}
        required = set(operation.input_schema.get('required') or ())
        if properties:
            lines += ['| argument | type | required | notes |', '| --- | --- | --- | --- |']
            for name, schema in properties.items():
                default = f'default `{schema["default"]}`' if 'default' in schema else ''
                notes = ' · '.join(item for item in (_escape_cell(schema.get('description', '')), default) if item)
                lines.append(
                    f'| `{name}` | {_escape_cell(schema.get("type", "any"))} | '
                    f'{"yes" if name in required else "no"} | {notes} |'
                )
            lines.append('')
        else:
            lines += ['_No arguments._', '']
        lines += [
            f'- CLI: `{_cli_usage(operation)}`',
            f'- MCP tool: `{operation.id.replace(".", "_")}`',
            f'- HTTP: `POST /api/operations/{operation.group}/{operation.verb}`',
        ]
        if operation.approval:
            lines.append('- Consent: the owner must grant this exact call (`cixi approval grant <digest>`).')
        if operation.dry_run:
            lines.append('- `--dry-run` / `dry_run: true` returns what would be written and writes nothing.')
        errors = ', '.join(f'`{code}`' for code in operation.errors) or "the handler's own named refusal"
        lines += [f'- Refusals: {errors} — read the sentence, do not retry unchanged.', '']
    lines += [
        '## Accepting the answer',
        '',
        'A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable',
        'code with one readable sentence. Treat an unknown id, a missing column and a missing login as',
        'answers to report, never as a reason to guess a value.',
        '',
    ]
    return '\n'.join(lines)


def skill_files() -> dict[str, str]:
    """``{'<group>': markdown}`` for every group; a group with no guidance is a defect."""
    groups = sorted({operation.group for operation in operations.all_operations()})
    missing = [group for group in groups if group not in GROUP_GUIDANCE]
    if missing:
        raise ValueError(f'operation groups with no skill guidance: {missing}')
    return {group: _skill(group) for group in groups}


def docs_index() -> str:
    """The generated index that links every skill, the document and both type stubs."""
    rows = []
    for group in sorted(skill_files()):
        operations_in_group = [operation for operation in operations.all_operations() if operation.group == group]
        rows.append(f'| `{group}` | {len(operations_in_group)} | [skill](skills/{group}.md) |')
    return '\n'.join(
        [
            '# Operations',
            '',
            'Generated from the operation registry by `tools/gen_operations.py` — do not edit by hand.',
            'One declaration (`backend/capabilities_kernel/operations.py`) is projected here as an HTTP API,',
            'typed stubs and the teaching pages a host installs. The CLI (`cixi`) and MCP serve the same',
            'verbs and the same argument schemas.',
            '',
            '## Documents',
            '',
            '- [OpenAPI 3.1](openapi.json) — every operation as `POST /api/operations/<group>/<verb>`.',
            '- [Python types](sdk/cixi_operations.pyi) — one `TypedDict` per operation.',
            '- [TypeScript types](sdk/cixi-operations.d.ts) — one interface per operation.',
            '- [Capability coverage](coverage.md) — every declared node, operator, chart, platform and',
            '  document family, with the operation that reaches it.',
            '',
            '## Skills by group',
            '',
            '| group | operations | page |',
            '| --- | --- | --- |',
            *rows,
            '',
            'The server answers `GET /api/operations` with the catalogue and',
            '`GET /api/operations/openapi.json` with the document above, so a hosted client can import it',
            'directly. A local client can run `cixi ops --json` instead.',
            '',
        ]
    )


def coverage() -> list[dict]:
    """One row per declared capability and the operations that reach it (empty is a product gap).

    The vocabulary comes from the kernel registries the canvas itself reads, so this page cannot
    claim coverage for a node or chart the build does not ship. ``operations`` is the reach: a
    catalogue op to discover it, an executor op to use it.
    """
    from capabilities import registry as platform_matrix
    from capabilities_kernel import registry

    from services.analysis.ops import OPS
    from services.biblio.formats import accepted_extensions
    from services.charts.registry import CHART_TYPES

    rows = []
    node_ops = ('capability.list', 'canvas.add_node', 'workflow.run')
    list_only = ('capability.list', 'workflow.run')
    for manifest in registry.manifests('node'):
        rows.append({'kind': 'node', 'id': manifest.identity.id, 'operations': list(node_ops)})
    for operator in sorted(OPS):
        rows.append({'kind': 'operator', 'id': operator, 'operations': ['analysis.catalog', 'analysis.run']})
    for chart in sorted(CHART_TYPES):
        rows.append({'kind': 'chart', 'id': chart, 'operations': ['chart.catalog', 'chart.render']})
    for platform in platform_matrix.platform_ids():
        rows.append({'kind': 'platform', 'id': platform, 'operations': list(list_only)})
    rows.append(
        {
            'kind': 'biblio',
            'id': 'import (' + ', '.join(sorted(accepted_extensions())) + ')',
            'operations': ['biblio.sources', 'workspace.import'],
        }
    )
    rows.append({'kind': 'biblio', 'id': 'network', 'operations': ['biblio.build']})
    rows.append({'kind': 'paper', 'id': 'latex document', 'operations': ['paper.build']})
    rows.append({'kind': 'report', 'id': 'html document', 'operations': ['report.render']})
    return rows


def coverage_page() -> str:
    """The generated capability × operation page; a family with no operation is named as a gap."""
    rows = coverage()
    counts: dict[str, int] = {}
    for row in rows:
        counts[row['kind']] = counts.get(row['kind'], 0) + 1
    lines = [
        '# Capability coverage',
        '',
        'Generated by `tools/gen_operations.py` from the same registries the canvas reads. Every',
        'declared capability lists the operations that reach it; a blank cell would be a product gap.',
        '',
        '| kind | declared |',
        '| --- | --- |',
        *[f'| {kind} | {count} |' for kind, count in sorted(counts.items())],
        '',
        '| kind | id | operations |',
        '| --- | --- | --- |',
    ]
    for row in rows:
        reach = ', '.join(f'`{operation_id}`' for operation_id in row['operations'])
        lines.append(f'| {row["kind"]} | `{row["id"]}` | {reach or "—"} |')
    lines += [
        '',
        'How the reach works: a node is edited by the canvas verbs and run by `workflow.run`; an operator',
        'is executed by `analysis.run` after `analysis.catalog`; a chart is rendered by `chart.render`',
        'after `chart.catalog`; a platform is chosen in a workflow and crawled by `workflow.run`.',
        '',
    ]
    return '\n'.join(lines)
