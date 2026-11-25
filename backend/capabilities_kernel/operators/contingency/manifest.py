"""The cross-tabulation capability: two categorical columns into one long chart-ready table."""

from capabilities_kernel.manifest import ParamSpec
from capabilities_kernel.operator import PanelField, Reads, Writes, operator_manifest

MANIFEST = operator_manifest(
    'contingency',
    title_key='op.contingency',
    category='statistics',
    order=150,
    summary='把两个类别列交叉列联，输出每格的计数、期望计数与行内占比。',
    when_to_use='论文附录的交叉列联表，或把两个类别的对应关系画成热力图。',
    when_not_to_use=('要按一列汇总数值用 groupby_agg；要检验格子是否独立，用处理节点的卡方检验。',),
    handler='services.analysis.ops.contingency:contingency',
    params=(
        ParamSpec(name='row_col', type='string', default='', widget='column'),
        ParamSpec(name='col_col', type='string', default='', widget='column'),
    ),
    reads=Reads(one=('row_col', 'col_col')),
    writes=Writes(mode='replace', columns=('row', 'col', 'count', 'expected', 'row_pct')),
    panel=(
        PanelField('row_col', 'row_col', 'settings.contingencyRow'),
        PanelField('col_col', 'col_col', 'settings.contingencyCol'),
    ),
)
