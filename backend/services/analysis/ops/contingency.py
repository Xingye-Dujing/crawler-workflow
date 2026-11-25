"""The ``contingency`` step: a two-column cross-tabulation for an appendix table or heatmap.

One operator per module (see ``ops/__init__.py``). Unlike ``groupby_agg`` it groups by TWO
categorical columns at once and emits a long table whose column names are the chart contract:
``row``/``col`` for the axes, ``count`` for the cell, ``expected`` for the independence
baseline and ``row_pct`` for the within-row share. An unanswerable pick is refused BY NAME,
never answered with an empty table a node would settle DONE over.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from i18n import t

OUTPUT_COLUMNS = ('row', 'col', 'count', 'expected', 'row_pct')


def contingency(df: pd.DataFrame, row_col: str = None, col_col: str = None) -> pd.DataFrame:
    """Return one row per non-empty cell of the two categorical columns."""
    row_col = str(row_col or '').strip()
    col_col = str(col_col or '').strip()
    columns = [str(c) for c in df.columns]
    if not row_col:
        raise ValueError(t('analysis.contingencyNoRow'))
    if not col_col:
        raise ValueError(t('analysis.contingencyNoCol'))
    if row_col not in columns:
        raise ValueError(t('analysis.contingencyMissing', col=row_col))
    if col_col not in columns:
        raise ValueError(t('analysis.contingencyMissing', col=col_col))

    labels = df[[row_col, col_col]].copy()
    for name in (row_col, col_col):
        labels = labels[labels[name].notna()]
        labels = labels[labels[name].astype(str).str.strip() != '']
    if labels.empty:
        raise ValueError(t('analysis.contingencyEmpty', cols=f'{row_col} × {col_col}'))

    table = pd.crosstab(labels[row_col], labels[col_col])
    if table.shape[0] < 2 or table.shape[1] < 2:
        raise ValueError(t('analysis.contingencyLevels', rows=table.shape[0], cols=table.shape[1]))

    expected = np.outer(table.sum(axis=1).to_numpy(), table.sum(axis=0).to_numpy()) / table.to_numpy().sum()
    rows = []
    for row_index, (row_label, counts) in enumerate(table.iterrows()):
        total = float(counts.sum())
        for col_index, (col_label, count) in enumerate(counts.items()):
            rows.append(
                {
                    'row': str(row_label),
                    'col': str(col_label),
                    'count': int(count),
                    'expected': round(float(expected[row_index, col_index]), 4),
                    'row_pct': round(float(count) * 100.0 / total, 4) if total else 0.0,
                }
            )
    return pd.DataFrame(rows, columns=list(OUTPUT_COLUMNS))
