"""Named host failures: a panel that cannot draw says why, never a blank surface."""

from __future__ import annotations


def state(manifest, environment: dict, hidden: set[str]) -> dict:
    """One panel's health for one account.

    ``environment`` is ``{'kind': 'cloud'|'local_web'|'desktop', 'capabilities': {...}}``. A missing
    host power is ``failed`` with the power named, not a hidden panel the user cannot explain.
    """
    if manifest.id in hidden and not any(item.required for item in manifest.placements):
        return {'state': 'disabled'}
    kind = str((environment or {}).get('kind') or 'local_web')
    if manifest.local_only and kind == 'cloud':
        return {'state': 'failed', 'reason': 'cloud_refused'}
    caps = (environment or {}).get('capabilities') or {}
    missing = [name for name in manifest.capabilities if not caps.get(name)]
    if missing:
        return {'state': 'failed', 'reason': 'requires', 'detail': missing[0]}
    return {'state': 'active'}
