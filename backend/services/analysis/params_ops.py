"""Flat panel fields -> typed kwargs for the table-shaped analysis operations.

Split out of ``params.py`` so that module stays inside its frozen line budget: these three
normalizers are one concern (shaping a table), and ``normalize_analysis_params`` delegates to
them with the same helpers it already uses. No behaviour changes for existing canvases.
"""

from core.refs import as_bool
from core.values import optional_float, optional_int


def _int(value):
    return optional_int(value)


def _float(value):
    return optional_float(value)


def normalize_extra(op: str, params: dict) -> dict:
    if op == 'sample_rows':
        result = {'n': _int(params.get('n')), 'frac': _float(params.get('frac'))}
        seed = _int(params.get('seed'))
        if seed is not None:
            result['seed'] = seed
        return result
    if op == 'contingency':
        return {'row_col': params.get('row_col', ''), 'col_col': params.get('col_col', '')}
    if op == 'split_table':
        # One vocabulary: the panel keys, the manifest's canonical params and the generated docs
        # are the same names. A `split_*` alias used to make a requested 6/4 split silently become
        # an auto-count split when only one spelling was read.
        return {
            'mode': str(params.get('mode') or 'auto').strip(),
            'shard_count': _int(params.get('shard_count')) or 0,
            'ratios': str(params.get('ratios') or '').strip(),
            # The gate is authoritative: a blank means "no box filled" and is refused by name.
            # The operator's own signature default serves direct Python callers only.
            'shard_column': str(params.get('shard_column') or '').strip(),
            'shuffle': as_bool(params.get('shuffle'), False),
            'seed': _int(params.get('seed')),
        }
    return {}
