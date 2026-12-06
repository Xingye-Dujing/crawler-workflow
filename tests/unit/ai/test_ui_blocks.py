"""The declarative block catalogue: one declaration feeds the prompt, the validator and the preview.

A block is drawn by the panel, so the server must refuse a tree the panel cannot draw before the
turn claims it produced one. These cases pin the vocabulary, the bounds and the refusal wording.
"""

from pathlib import Path

import pytest
from ai import previews, ui_blocks, validators

from i18n import t

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[3]


def _card() -> dict:
    return {
        'type': 'Card',
        'title': '结果',
        'children': [
            {'type': 'Text', 'text': '两组的差异如下。'},
            {'type': 'Table', 'columns': ['组', '均值'], 'rows': [['A', 1.2], ['B', 2.4]]},
            {'type': 'BarChart', 'labels': ['A', 'B'], 'series': [{'name': '均值', 'values': [1.2, 2.4]}]},
        ],
    }


def test_every_catalogue_entry_reaches_the_prompt():
    text = ui_blocks.guidance()
    for name in ui_blocks.BLOCKS:
        assert f'- {name}(' in text, f'{name} is declared but never taught'


def test_the_renderer_implements_every_declared_block():
    source = (ROOT / 'ai_ui' / 'src' / 'components' / 'UiBlock.tsx').read_text(encoding='utf-8')
    for name in ui_blocks.BLOCKS:
        assert f"case '{name}':" in source, f'{name} is declared but the panel cannot draw it'


def test_a_legal_tree_passes_and_is_previewed():
    assert ui_blocks.block_problems(_card()) == []

    result = previews.preview('ui_block', {'block': _card()})
    assert result is not None
    assert result.summary == t('ai.preview.uiBlockSummary', n=4)
    assert {item.id for item in result.items} == {'Card', 'Text', 'Table', 'BarChart'}
    assert all(item.selectable is False for item in result.items)


def test_an_unknown_type_is_refused_by_name_with_the_allowed_list():
    problems = ui_blocks.block_problems({'type': 'Timeline', 'children': []})
    assert len(problems) == 1
    assert 'Timeline' in problems[0] and 'Stack' in problems[0]


def test_an_unknown_prop_is_refused_rather_than_ignored():
    problems = ui_blocks.block_problems({'type': 'Text', 'text': 'x', 'style': 'red'})
    assert any('style' in problem for problem in problems)


def test_a_missing_required_prop_is_named():
    problems = ui_blocks.block_problems({'type': 'Table', 'columns': ['a']})
    assert any('rows' in problem for problem in problems)


def test_the_tree_is_bounded_in_depth_and_size():
    deep = {'type': 'Stack', 'children': []}
    cursor = deep
    for _ in range(ui_blocks.MAX_DEPTH + 1):
        child = {'type': 'Stack', 'children': []}
        cursor['children'].append(child)
        cursor = child
    assert any('deeper' in problem for problem in ui_blocks.block_problems(deep))

    wide = {'type': 'Stack', 'children': [{'type': 'Divider'} for _ in range(ui_blocks.MAX_NODES)]}
    assert any('more than' in problem for problem in ui_blocks.block_problems(wide))


def test_a_table_cell_must_be_text_or_a_number():
    bad = {'type': 'Table', 'columns': ['a'], 'rows': [[{'nested': True}]]}
    assert any('text or a number' in problem for problem in ui_blocks.block_problems(bad))


def test_the_validator_registers_the_kind_and_keeps_the_tree():
    legal = validators.check('ui_block', {'block': _card()})
    assert legal is not None and legal.ok is True
    assert legal.payload == {'block': _card()}

    refused = validators.check('ui_block', {'block': {'type': 'Nope'}})
    assert refused is not None and refused.ok is False
    assert refused.message == t('ai.uiBlockInvalid', detail='; '.join(refused.problems[:3]))


def _minimal(name: str) -> dict:
    """One legal node per catalogue entry, so the export renderer is asked about every name."""
    return {
        'Stack': {'type': 'Stack', 'children': []},
        'Row': {'type': 'Row', 'children': []},
        'Card': {'type': 'Card', 'title': 'title', 'children': []},
        'Text': {'type': 'Text', 'text': 'text'},
        'Callout': {'type': 'Callout', 'text': 'text'},
        'Badge': {'type': 'Badge', 'label': 'label'},
        'Divider': {'type': 'Divider'},
        'Stat': {'type': 'Stat', 'label': 'label', 'value': 3},
        'KeyValue': {'type': 'KeyValue', 'items': [{'label': 'a', 'value': 1}]},
        'Table': {'type': 'Table', 'columns': ['a'], 'rows': [['b']]},
        'Progress': {'type': 'Progress', 'label': 'label', 'value': 5, 'max': 10},
        'BarChart': {'type': 'BarChart', 'labels': ['a'], 'series': [{'name': 's', 'values': [1]}]},
        'LineChart': {'type': 'LineChart', 'labels': ['a'], 'series': [{'name': 's', 'values': [1]}]},
    }[name]


def test_the_static_export_draws_every_declared_block():
    for name in ui_blocks.BLOCKS:
        assert ui_blocks.render_html(_minimal(name)), f'{name} is declared but the export cannot draw it'


def test_the_static_export_escapes_its_text_and_skips_an_unknown_node():
    drawn = ui_blocks.render_html({'type': 'Text', 'text': '<b>not markup</b>'})
    assert '&lt;b&gt;not markup&lt;/b&gt;' in drawn
    assert '<b>' not in drawn

    assert ui_blocks.render_html({'type': 'Timeline', 'children': []}) == ''
    assert ui_blocks.render_html('not a block') == ''


def test_the_static_export_draws_an_older_tree_that_exceeds_a_writing_bound():
    text = 'x' * (ui_blocks.MAX_TEXT + 1)
    drawn = ui_blocks.render_html({'type': 'Card', 'title': 't', 'children': [{'type': 'Text', 'text': text}]})

    assert text in drawn, 'a stored artifact predates the write bound; the export still shows it'
