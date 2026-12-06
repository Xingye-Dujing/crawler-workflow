"""The block vocabulary a ``ui_block`` artifact may use.

One declaration serves three consumers: the validator (is this tree legal?), the preview (what the
reader will see) and the system prompt (how to write one). The browser renders the same names with
its own components; a name it does not implement is refused here before the turn claims it drew
something.

A block is plain JSON, not a text language: the model already answers every other proposal with a
tool-call payload, and the server must check the same tree the browser draws. A DSL would put the
catalogue in the browser only and leave the server unable to refuse a name it cannot render.
"""

from __future__ import annotations

from typing import Any

#: The tones a block may name; the renderer maps each to an OMM-ZEN token, never a raw colour.
TONES = ('neutral', 'info', 'success', 'warning', 'error')

#: Component name -> prop -> prop kind. A trailing ``?`` marks an optional prop. A prop kind is one
#: of ``blocks`` (child nodes), ``text`` (bounded plain text), ``scalar`` (text/number), ``tone``,
#: ``number``, ``labels`` (strings), ``rows`` (a table body), ``pairs`` (label/value rows) and
#: ``series`` (named numeric lines).
BLOCKS: dict[str, dict[str, str]] = {
    'Stack': {'children': 'blocks'},
    'Row': {'children': 'blocks'},
    'Card': {'title': 'text', 'children': 'blocks'},
    'Text': {'text': 'text'},
    'Callout': {'text': 'text', 'tone': 'tone?', 'title': 'text?'},
    'Badge': {'label': 'text', 'tone': 'tone?'},
    'Divider': {},
    'Stat': {'label': 'text', 'value': 'scalar', 'delta': 'text?', 'tone': 'tone?'},
    'KeyValue': {'items': 'pairs'},
    'Table': {'columns': 'labels', 'rows': 'rows'},
    'Progress': {'label': 'text', 'value': 'number', 'max': 'number?'},
    'BarChart': {'labels': 'labels', 'series': 'series', 'unit': 'text?'},
    'LineChart': {'labels': 'labels', 'series': 'series', 'unit': 'text?'},
}

#: One-line descriptions used by the prompt only; the browser has its own words for the reader.
BLOCK_NOTES: dict[str, str] = {
    'Stack': 'vertical container',
    'Row': 'side-by-side container, wraps on a narrow panel',
    'Card': 'titled box holding children',
    'Text': 'one paragraph of plain text',
    'Callout': 'a short note with a tone',
    'Badge': 'a small status word',
    'Divider': 'a horizontal rule',
    'Stat': 'one headline number with a label',
    'KeyValue': 'a short label/value list',
    'Table': 'columns plus rows; the first row is the body',
    'Progress': 'a bounded bar with a label',
    'BarChart': 'categories as bars; one or more named series',
    'LineChart': 'the same categories as a line',
}

#: Bounds that keep one block readable in a chat column and cheap to store.
MAX_NODES = 120
MAX_DEPTH = 6
MAX_TEXT = 2000
MAX_LABEL = 60
MAX_COLUMNS = 12
MAX_ROWS = 100
MAX_PAIRS = 20
MAX_SERIES = 4
MAX_VALUES = 80


def _problem(path: str, reason: str) -> str:
    return f'{path}: {reason}'


def _text(value: Any, path: str, problems: list[str], limit: int = MAX_TEXT) -> None:
    if not isinstance(value, str):
        problems.append(_problem(path, 'must be a string'))
    elif len(value) > limit:
        problems.append(_problem(path, f'longer than {limit} characters'))


def _labels(value: Any, path: str, problems: list[str]) -> None:
    if not isinstance(value, list):
        problems.append(_problem(path, 'must be a list of labels'))
        return
    if len(value) > MAX_VALUES:
        problems.append(_problem(path, f'more than {MAX_VALUES} labels'))
    for index, label in enumerate(value):
        _text(label, f'{path}[{index}]', problems, MAX_LABEL)


def _rows(value: Any, path: str, problems: list[str]) -> None:
    if not isinstance(value, list):
        problems.append(_problem(path, 'must be a list of rows'))
        return
    if len(value) > MAX_ROWS:
        problems.append(_problem(path, f'more than {MAX_ROWS} rows'))
    for index, row in enumerate(value):
        if not isinstance(row, list):
            problems.append(_problem(f'{path}[{index}]', 'must be a list of cells'))
            continue
        if len(row) > MAX_COLUMNS:
            problems.append(_problem(f'{path}[{index}]', f'more than {MAX_COLUMNS} cells'))
        for cell_index, cell in enumerate(row):
            if cell is not None and not isinstance(cell, (str, int, float, bool)):
                problems.append(_problem(f'{path}[{index}][{cell_index}]', 'must be text or a number'))
            elif isinstance(cell, str) and len(cell) > MAX_LABEL * 4:
                problems.append(_problem(f'{path}[{index}][{cell_index}]', 'cell too long'))


def _pairs(value: Any, path: str, problems: list[str]) -> None:
    if not isinstance(value, list):
        problems.append(_problem(path, 'must be a list of {label, value} rows'))
        return
    if len(value) > MAX_PAIRS:
        problems.append(_problem(path, f'more than {MAX_PAIRS} rows'))
    for index, row in enumerate(value):
        if not isinstance(row, dict) or 'label' not in row or 'value' not in row:
            problems.append(_problem(f'{path}[{index}]', 'must be an object with label and value'))
            continue
        _text(row.get('label'), f'{path}[{index}].label', problems, MAX_LABEL)
        cell = row.get('value')
        if cell is not None and not isinstance(cell, (str, int, float, bool)):
            problems.append(_problem(f'{path}[{index}].value', 'must be text or a number'))
        elif isinstance(cell, str) and len(cell) > MAX_LABEL * 4:
            problems.append(_problem(f'{path}[{index}].value', 'value too long'))


def _series(value: Any, path: str, problems: list[str]) -> None:
    if not isinstance(value, list) or not value:
        problems.append(_problem(path, 'must be a non-empty list of series'))
        return
    if len(value) > MAX_SERIES:
        problems.append(_problem(path, f'more than {MAX_SERIES} series'))
    for index, row in enumerate(value):
        if not isinstance(row, dict) or 'values' not in row:
            problems.append(_problem(f'{path}[{index}]', 'must be an object with name and values'))
            continue
        if 'name' in row:
            _text(row.get('name'), f'{path}[{index}].name', problems, MAX_LABEL)
        values = row.get('values')
        if not isinstance(values, list):
            problems.append(_problem(f'{path}[{index}].values', 'must be a list of numbers'))
            continue
        if len(values) > MAX_VALUES:
            problems.append(_problem(f'{path}[{index}].values', f'more than {MAX_VALUES} values'))
        for value_index, number in enumerate(values):
            if number is not None and not isinstance(number, (int, float)):
                problems.append(_problem(f'{path}[{index}].values[{value_index}]', 'must be a number'))


def _number(value: Any, path: str, problems: list[str]) -> None:
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        problems.append(_problem(path, 'must be a number'))


def _node(node: Any, path: str, depth: int, problems: list[str], budget: list[int]) -> None:
    budget[0] -= 1
    if budget[0] < 0:
        problems.append(_problem(path, f'the block has more than {MAX_NODES} nodes'))
        return
    if depth > MAX_DEPTH:
        problems.append(_problem(path, f'nested deeper than {MAX_DEPTH}'))
        return
    if not isinstance(node, dict):
        problems.append(_problem(path, 'must be an object with a type'))
        return
    name = str(node.get('type') or '')
    props = BLOCKS.get(name)
    if props is None:
        problems.append(_problem(path, f'unknown block type {name or "(empty)"}; use one of {", ".join(BLOCKS)}'))
        return
    for key in node:
        if key != 'type' and key not in props:
            problems.append(_problem(f'{path}.{key}', f'{name} has no prop {key!r}'))
    for key, kind in props.items():
        optional = kind.endswith('?')
        base = kind.rstrip('?')
        if key not in node:
            if not optional:
                problems.append(_problem(f'{path}.{key}', f'{name} needs {key}'))
            continue
        value = node.get(key)
        here = f'{path}.{key}'
        if base == 'blocks':
            if not isinstance(value, list):
                problems.append(_problem(here, 'must be a list of child blocks'))
                continue
            for index, child in enumerate(value):
                _node(child, f'{here}[{index}]', depth + 1, problems, budget)
        elif base == 'text':
            _text(value, here, problems)
        elif base == 'scalar':
            if isinstance(value, bool) or not isinstance(value, (str, int, float)):
                problems.append(_problem(here, 'must be text or a number'))
            elif isinstance(value, str) and len(value) > MAX_LABEL:
                problems.append(_problem(here, f'longer than {MAX_LABEL} characters'))
        elif base == 'tone':
            if value not in TONES:
                problems.append(_problem(here, f'must be one of {", ".join(TONES)}'))
        elif base == 'number':
            _number(value, here, problems)
        elif base == 'labels':
            _labels(value, here, problems)
        elif base == 'rows':
            _rows(value, here, problems)
        elif base == 'pairs':
            _pairs(value, here, problems)
        elif base == 'series':
            _series(value, here, problems)


def block_problems(block: Any) -> list[str]:
    """Every reason *block* cannot be drawn, bounded to five lines for the model to repair."""
    found: list[str] = []
    _node(block, 'block', 0, found, [MAX_NODES])
    return found[:5]


def count_nodes(block: Any) -> int:
    """How many blocks the tree holds; a non-object counts as one so the preview never says zero."""
    if not isinstance(block, dict):
        return 1
    total = 1
    for key, kind in BLOCKS.get(str(block.get('type') or ''), {}).items():
        if kind.rstrip('?') == 'blocks':
            total += sum(count_nodes(child) for child in block.get(key) or [])
    return total


def types_used(block: Any) -> dict[str, int]:
    """Component name -> how many nodes use it, for the preview's one-line description."""
    used: dict[str, int] = {}
    if not isinstance(block, dict):
        return used
    name = str(block.get('type') or '')
    if name:
        used[name] = used.get(name, 0) + 1
    for key, kind in BLOCKS.get(name, {}).items():
        if kind.rstrip('?') == 'blocks':
            for child in block.get(key) or []:
                for child_name, count in types_used(child).items():
                    used[child_name] = used.get(child_name, 0) + count
    return used


def guidance() -> str:
    """The prompt section that teaches the model this vocabulary, generated from ``BLOCKS``."""
    lines = [
        '## Structured results in chat',
        'When a comparison, a table, a few numbers or a progress bar reads better than prose, call',
        'present_artifact(kind="ui_block", payload={"block": <node>}) instead of writing a Markdown table.',
        'A node is {"type": "<Name>", ...props}; children are nodes. Available blocks:',
    ]
    for name, props in BLOCKS.items():
        shape = ', '.join(f'{key}' + ('?' if kind.endswith('?') else '') for key, kind in props.items())
        lines.append(f'- {name}({shape}): {BLOCK_NOTES.get(name, "")}')
    lines.extend(
        [
            f'Limits: depth <= {MAX_DEPTH}, <= {MAX_NODES} nodes, text <= {MAX_TEXT} characters,',
            f'table <= {MAX_ROWS} rows x {MAX_COLUMNS} columns, <= {MAX_SERIES} series.',
            'A block is read-only: it shows a result, it never asks a question or applies a change.',
        ]
    )
    return '\n'.join(lines)
