"""The ``split_table`` step: tag rows with a shard number for downstream output nodes.

The engine gives every downstream node the same full table (fan-out is deliberately not a
splitter). This operator adds one column — by default ``分片`` — and each 输出 node then filters
by its own ``shard_index``. No per-edge routing is added to the run loop, so assets, resume and
the existing one-table-per-node contract stay intact.
"""

from __future__ import annotations

import pandas as pd
from core.refs import as_bool

from i18n import t

OUTPUT_COLUMN = '分片'


def split_table(
    df: pd.DataFrame,
    mode: str = 'auto',
    shard_count: int = 0,
    ratios: str = '',
    shard_column: str = None,
    shuffle: bool = False,
    seed: int = None,
    downstream=None,
) -> pd.DataFrame:
    """Return the input rows with a 1-based shard id added in place.

    ``downstream`` is the generic graph fact the manifest declares: the types of this node's direct
    downstream nodes, in canvas order. The operator — not the shared executor — decides what to do
    with it, which is the whole point of the seam.
    """
    column = str(shard_column or '').strip() or OUTPUT_COLUMN
    shuffle = as_bool(shuffle, False)
    try:
        count = int(shard_count) if shard_count not in (None, '') else 0
    except (TypeError, ValueError):
        count = 0
    weights = None
    if str(mode or 'auto').strip() == 'ratio':
        try:
            weights = [float(piece.strip()) for piece in str(ratios or '').split(',') if piece.strip()]
        except ValueError:
            weights = []
        if len(weights) < 2 or any(w <= 0 for w in weights):
            raise ValueError(t('analysis.splitNeedRatio'))
        total = sum(weights)
        if abs(total - 1.0) > 1e-6:
            raise ValueError(t('analysis.splitRatioSum', **{'sum': round(total, 4)}))
        count = len(weights)
    # Auto mode takes its answer from the canvas the run is actually executing: one shard per
    # connected output node. A fixed count is authoritative; ratio mode keeps its own count, but
    # the graph is still consulted for the one fact that loses data: a shard with no output node
    # writing it. That check does not change HOW MANY shards the user asked for.
    outputs = None
    if downstream is not None:
        outputs = sum(1 for kind in downstream if str(kind) == 'output')
    if str(mode or 'auto').strip() == 'auto' and count < 2 and downstream is not None:
        count = outputs or 0
    if count < 2:
        raise ValueError(t('analysis.splitNoDownstream'))
    if outputs and outputs != count:
        raise ValueError(t('analysis.splitOutputMismatch', count=count, outputs=outputs))
    if len(df) < count:
        raise ValueError(t('analysis.splitTooFewRows', n=len(df), count=count))

    order = list(range(len(df)))
    if shuffle:
        position_of = {label: position for position, label in enumerate(df.index)}
        shuffled = df.sample(frac=1.0, random_state=int(seed) if seed not in (None, '') else 42).index.tolist()
        order = [position_of[label] for label in shuffled]
    out = df.copy()
    if weights is None:
        edges = [round(len(order) * i / count) for i in range(count + 1)]
    else:
        edges = [0]
        for weight in weights:
            edges.append(min(len(order), edges[-1] + round(len(order) * weight)))
        edges[-1] = len(order)
    shard_by_position = [0] * len(df)
    for shard in range(count):
        for position in range(edges[shard], edges[shard + 1]):
            shard_by_position[order[position]] = shard + 1
    total_by_shard = [shard_by_position.count(shard + 1) for shard in range(count)]
    if 0 in total_by_shard:
        # ADR-005: an empty shard is refused by name. It used to travel downstream and fail only
        # at the output node's write (after the crawl was paid for), or vanish when no output
        # node was wired to that shard.
        empty = total_by_shard.index(0) + 1
        raise ValueError(t('analysis.splitEmptyShard', index=empty, count=count, rows=len(df)))
    out[column] = shard_by_position
    return out
