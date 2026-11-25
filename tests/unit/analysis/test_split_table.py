"""Contract cases for the ``split_table`` operator (manifest + deterministic split)."""

import pandas as pd
import pytest

from services.analysis.ops.split_table import split_table

pytestmark = pytest.mark.unit


def _rows(n=10):
    return pd.DataFrame({'正文': [f'row-{i}' for i in range(n)]})


def test_auto_mode_splits_by_the_resolved_count_in_row_order():
    out = split_table(_rows(), mode='auto', shard_count=3)
    assert list(out.columns) == ['正文', '分片']
    assert out['分片'].tolist() == [1, 1, 1, 2, 2, 2, 2, 3, 3, 3]


def test_ratio_mode_honours_the_given_weights():
    out = split_table(_rows(), mode='ratio', ratios='0.6,0.4')
    assert out['分片'].tolist() == [1] * 6 + [2] * 4
    assert split_table(_rows(7), mode='ratio', ratios='0.5,0.5')['分片'].tolist() == [1] * 4 + [2] * 3


def test_a_custom_shard_column_is_used_verbatim():
    out = split_table(_rows(4), mode='auto', shard_count=2, shard_column='shard')
    assert 'shard' in out.columns and '分片' not in out.columns


def test_auto_mode_counts_the_downstream_output_nodes_the_operator_was_handed():
    """The graph fact is the operator's own answer, not a branch in the shared executor."""
    out = split_table(_rows(9), mode='auto', downstream=('output', 'output', 'output'))
    assert out['分片'].tolist() == [1] * 3 + [2] * 3 + [3] * 3
    # Only 输出 nodes are shards; a chart wire is not a file to write.
    assert split_table(_rows(9), mode='auto', downstream=('output', 'visualize', 'output'))['分片'].max() == 2
    # An explicit count still wins, and ratio mode keeps its own count.
    assert split_table(_rows(9), mode='auto', shard_count=2, downstream=('output', 'output'))['分片'].max() == 2
    assert split_table(_rows(10), mode='ratio', ratios='0.6,0.4', downstream=('output', 'output'))['分片'].max() == 2


def test_an_empty_shard_is_refused_by_name():
    # 2 rows at 0.9/0.1: the second shard would be empty. ADR-005 refuses that here, not at the
    # output node after the crawl was paid for.
    with pytest.raises(ValueError) as caught:
        split_table(_rows(2), mode='ratio', ratios='0.9,0.1')
    assert '2' in str(caught.value) and '分片' in str(caught.value)


def test_a_shard_with_no_connected_output_is_refused():
    # Three ratios but two output nodes: the third shard's rows would never be written.
    with pytest.raises(ValueError) as caught:
        split_table(_rows(10), mode='ratio', ratios='0.5,0.3,0.2', downstream=('output', 'output'))
    assert '3' in str(caught.value) and '2' in str(caught.value)


def test_shuffle_is_reproducible_with_a_seed():
    first = split_table(_rows(20), mode='auto', shard_count=2, shuffle=True, seed=7)
    second = split_table(_rows(20), mode='auto', shard_count=2, shuffle=True, seed=7)
    assert first['分片'].tolist() == second['分片'].tolist()
    assert first['分片'].tolist() != [1] * 10 + [2] * 10


@pytest.mark.parametrize(
    ('kwargs', 'word'),
    [
        ({'mode': 'auto', 'shard_count': 0}, '输出文件'),
        ({'mode': 'ratio', 'ratios': '0.5'}, '比例'),
        ({'mode': 'ratio', 'ratios': '0.3,0.3'}, '1'),
        ({'mode': 'auto', 'shard_count': 4}, '不足'),
    ],
)
def test_unanswerable_requests_refuse_by_name(kwargs, word):
    with pytest.raises(ValueError) as caught:
        split_table(_rows(3), **kwargs)
    assert word in str(caught.value)


def test_the_manifest_projects_the_live_control_and_normalizes_params():
    from services.analysis.ops import OPS
    from services.analysis.params import normalize_analysis_params

    assert OPS['split_table'] is split_table
    assert normalize_analysis_params('split_table', {'mode': 'ratio', 'ratios': '0.6,0.4'}) == {
        'mode': 'ratio',
        'shard_count': 0,
        'ratios': '0.6,0.4',
        'shard_column': '',
        'shuffle': False,
        'seed': None,
    }


def test_generated_docs_and_the_panel_share_one_parameter_vocabulary():
    """A second `split_*` spelling made a requested 6/4 split silently become an auto-count split."""
    from services.analysis.params import normalize_analysis_params

    canonical = normalize_analysis_params(
        'split_table',
        {'mode': 'ratio', 'ratios': '0.6,0.4', 'shard_column': 'P', 'shuffle': 'true', 'seed': '7'},
    )
    assert canonical == {
        'mode': 'ratio',
        'shard_count': 0,
        'ratios': '0.6,0.4',
        'shard_column': 'P',
        'shuffle': True,
        'seed': 7,
    }
    # An old stray `split_*` key is ignored instead of competing with the canonical one.
    stray = normalize_analysis_params('split_table', {'mode': 'ratio', 'split_mode': 'auto'})
    assert stray['mode'] == 'ratio'


def test_the_shared_analysis_executor_does_not_name_this_operator():
    """A second consumer of `graph_inputs` must not have to edit the shared layer."""
    from pathlib import Path

    import nodes.executors.analysis as executor

    source = Path(executor.__file__).read_text(encoding='utf-8')
    assert 'split_table' not in source, 'the shared executor branched on an operator name again'
    assert 'graph=graph' in source, 'the shared executor must still hand over the generic fact'


def test_a_blank_shard_column_is_refused_by_the_gate_with_its_own_name():
    """One answer, not two: the manifest's nonblank rule owns the pipeline path."""
    from services.analysis.contracts import validate_step
    from services.analysis.params import normalize_analysis_params

    params = normalize_analysis_params('split_table', {'mode': 'ratio', 'ratios': '0.6,0.4'})
    with pytest.raises(Exception) as caught:
        validate_step(_rows(10), 'split_table', params)
    assert 'shard_column' in str(caught.value)
    # Direct callers still get the operator's signature default without going through the gate.
    assert split_table(_rows(10), mode='auto', shard_count=2)['分片'].tolist() == [1] * 5 + [2] * 5
