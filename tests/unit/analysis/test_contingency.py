"""Contract cases for the ``contingency`` analysis operator (manifest + one frame)."""

import pandas as pd
import pytest

from services.analysis.ops.contingency import OUTPUT_COLUMNS, contingency

pytestmark = pytest.mark.unit


@pytest.fixture
def frame():
    return pd.DataFrame(
        {
            '场景': ['课堂', '课堂', '宿舍', '宿舍', '课堂', '宿舍'],
            '主张': ['AA', 'AB', 'AA', 'AB', 'AA', 'AB'],
        }
    )


def test_the_output_columns_are_the_chart_contract(frame):
    out = contingency(frame, '场景', '主张')
    assert list(out.columns) == list(OUTPUT_COLUMNS)
    assert set(out['row']) == {'课堂', '宿舍'}
    assert set(out['col']) == {'AA', 'AB'}
    assert int(out['count'].sum()) == len(frame)
    assert out['count'].sum() == out['expected'].sum()
    assert all(abs(group['row_pct'].sum() - 100.0) < 1e-6 for _, group in out.groupby('row'))


def test_blank_labels_do_not_become_a_category(frame):
    frame.loc[0, '场景'] = ''
    out = contingency(frame, '场景', '主张')
    assert int(out['count'].sum()) == len(frame) - 1


def test_a_missing_column_refuses_by_name(frame):
    with pytest.raises(ValueError) as caught:
        contingency(frame, 'nope', '主张')
    assert 'nope' in str(caught.value)


def test_a_one_level_column_refuses_instead_of_an_empty_table(frame):
    frame['主张'] = 'AA'
    with pytest.raises(ValueError):
        contingency(frame, '场景', '主张')


def test_the_manifest_projects_into_the_operator_catalogue():
    from services.analysis.ops import OPS
    from services.analysis.params import normalize_analysis_params

    assert OPS['contingency'] is contingency
    assert normalize_analysis_params('contingency', {'row_col': '场景', 'col_col': '主张'}) == {
        'row_col': '场景',
        'col_col': '主张',
    }
