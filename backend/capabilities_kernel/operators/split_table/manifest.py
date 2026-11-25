"""Split a table into shards that downstream output nodes can save one by one."""

from capabilities_kernel.manifest import ParamSpec
from capabilities_kernel.operator import PanelField, Reads, Writes, operator_manifest

MANIFEST = operator_manifest(
    'split_table',
    title_key='op.split_table',
    category='clean',
    order=145,
    summary='按行序把一张表切成若干分片，每行写入分片编号。',
    when_to_use='按比例拆分，或按已连接的输出文件节点数量均分后逐份落盘。',
    when_not_to_use=('只想减少行数用 sample_rows；要逐连线不同数据请改用多个采样/筛选步骤。',),
    handler='services.analysis.ops.split_table:split_table',
    params=(
        ParamSpec(name='mode', type='string', default='auto', enum=('auto', 'ratio'), widget='select'),
        ParamSpec(name='shard_count', type='integer', default=0, minimum=0),
        ParamSpec(name='ratios', type='string', default='', widget='text'),
        ParamSpec(name='shard_column', type='string', default='分片', widget='text'),
        ParamSpec(name='shuffle', type='boolean', default=False, widget='switch'),
        ParamSpec(name='seed', type='integer', default=None),
    ),
    # The gate requires the name the operator will write; the normalizer fills the declared
    # default ('分片') so an untouched form is a legal, named split rather than a blank refusal.
    reads=Reads(nonblank=('shard_column',)),
    # The count in `auto` mode is a fact of the canvas, not of the form. Declaring the graph
    # input keeps the shared executor ignorant of this operator's name.
    graph_inputs=('downstream',),
    writes=Writes(mode='add', add=(('shard_column', '分片'),)),
    # Panel keys ARE the canonical parameter names. A `split_*` prefix here was a second vocabulary:
    # generated docs taught `ratios`, the form wrote `split_ratios`, and a 6/4 request silently
    # became an auto-count split because only one of the two names was read.
    panel=(
        PanelField('_live', '', 'settings.splitLive', control='live'),
        PanelField(
            'mode',
            'mode',
            'settings.splitMode',
            control='select',
            default='auto',
            options=(('auto', 'settings.splitAuto'), ('ratio', 'settings.splitRatio')),
        ),
        PanelField(
            'shard_count',
            'shard_count',
            'settings.splitCount',
            control='number',
            default=0,
            hide_when=('mode', ('ratio',)),
        ),
        PanelField('ratios', 'ratios', 'settings.splitRatios', hide_when=('mode', ('auto',))),
        PanelField('shard_column', 'shard_column', 'settings.splitColumn', default='分片'),
        PanelField('shuffle', 'shuffle', 'settings.splitShuffle', control='checkbox'),
        PanelField('seed', 'seed', 'settings.seed', control='number'),
    ),
)
