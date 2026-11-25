"""A table-split save node writes its own share, or refuses by name."""

import pytest
from nodes.executors.output import execute_output_node

pytestmark = pytest.mark.unit


def _node(index, column='分片'):
    return {
        'id': 'out1',
        'type': 'output',
        'params': {
            'operation': 'save',
            'format': 'csv',
            'filename': f'shard-{index}.csv',
            'shard_column': column,
            'shard_index': index,
        },
    }


def _rows():
    return [{'正文': f'row-{i}', '分片': 1 if i < 3 else 2} for i in range(6)]


def test_each_output_node_writes_only_its_share(tmp_path, monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module.Config, 'EXPORT_DIR', str(tmp_path))
    result = execute_output_node(_node(2), _rows())
    assert len(result) == 3, result
    written = list(tmp_path.rglob('shard-2.csv'))
    assert len(written) == 1, written
    text = written[0].read_text(encoding='utf-8-sig')
    assert 'row-3' in text and 'row-0' not in text


def test_an_empty_shard_refuses_instead_of_writing_an_empty_file(tmp_path, monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module.Config, 'EXPORT_DIR', str(tmp_path))
    with pytest.raises(ValueError) as caught:
        execute_output_node(_node(3), _rows())
    assert '3' in str(caught.value)
    assert not list(tmp_path.rglob('shard-3.csv'))


def test_an_unknown_shard_column_is_named(tmp_path, monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module.Config, 'EXPORT_DIR', str(tmp_path))
    with pytest.raises(ValueError) as caught:
        execute_output_node(_node(1, 'nope'), _rows())
    assert 'nope' in str(caught.value)
