"""Per-account panel layout: the profile, hidden ids, order, the active panel and small UI state.

The account file is the one durable fact. A project may only *require* visibility and suggest an
order (``.cixi/panels.json``), so opening a shared project cannot add code or force a surface open.
Precedence is builtin < project < account.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from runtime import paths, project_context

from panel_host import profiles

FILE = 'panels.json'
#: Small UI continuity (the folder a viewer last opened, a list filter). Never file content.
MAX_STATE = 16 * 1024
_KEYS = frozenset({'profile', 'hidden', 'order', 'active', 'state'})


def path(account: str) -> Path:
    return Path(paths.for_account(account).data_dir) / FILE


def defaults() -> dict:
    return {'profile': profiles.DEFAULT, 'hidden': [], 'order': {}, 'active': 'chat', 'state': {}}


def _clean(raw, label: str) -> dict:
    """Validate one layout object; a malformed field is refused by name, never guessed."""
    if raw is None:
        return defaults()
    if not isinstance(raw, dict):
        raise ValueError(f'{label} is not an object')
    out = defaults()
    profile = str(raw.get('profile') or profiles.DEFAULT)
    if profile not in profiles.PROFILES:
        raise ValueError(f'unknown panel profile: {profile}')
    out['profile'] = profile

    hidden = raw.get('hidden') or []
    if not isinstance(hidden, list):
        raise ValueError('panel hidden must be a list')
    out['hidden'] = [str(item) for item in hidden if str(item or '').strip()]

    order = raw.get('order') or {}
    if not isinstance(order, dict):
        raise ValueError('panel order must be an object')
    for key, value in order.items():
        try:
            number = int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f'panel order for {key} is not a number') from exc
        out['order'][str(key)] = max(0, min(1000, number))

    out['active'] = str(raw.get('active') or 'chat')
    state = raw.get('state') or {}
    if not isinstance(state, dict):
        raise ValueError('panel state must be an object')
    if len(json.dumps(state, ensure_ascii=False)) > MAX_STATE:
        raise ValueError('panel state is too large')
    out['state'] = state
    return out


def read(account: str) -> dict:
    target = path(account)
    try:
        raw = target.read_text(encoding='utf-8')
    except FileNotFoundError:
        return defaults()
    except OSError as exc:
        raise ValueError(f'panel layout is unreadable: {exc}') from exc
    try:
        return _clean(json.loads(raw), 'panel layout')
    except ValueError as exc:
        message = str(exc)
        if 'panel layout' in message:
            raise
        raise ValueError(f'panel layout is not JSON: {message}') from exc


def write(account: str, rows: dict) -> dict:
    cleaned = _clean(rows, 'panel layout')
    target = path(account)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + '.tmp')
    tmp.write_text(json.dumps(cleaned, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(tmp, target)
    return cleaned


def update(account: str, patch: dict) -> dict:
    if not isinstance(patch, dict):
        raise ValueError('panel layout patch must be an object')
    unknown = set(patch) - _KEYS
    if unknown:
        raise ValueError(f'unknown panel layout field: {", ".join(sorted(unknown))}')
    before = read(account)
    cleaned = write(account, {**before, **patch})
    # Only the map's shape matters to a watching host: `active`/`state` are continuity, and every
    # panel switch patches `active`, so publishing for those would refetch on every click.
    if any(cleaned[key] != before[key] for key in ('profile', 'hidden', 'order')):
        from panel_host import events

        events.publish('')
    return cleaned


def _suggested_order(raw) -> dict:
    """A project's order is a HINT, never authority: keep the entries a host can compare.

    The map sorts by ``int(order)``; a shared project file is untrusted input, so a value that is
    not a number used to raise there and take the whole boot map down (a 500 for both hosts).
    Dropping such a hint is the honest answer: the account's own order still wins, and the panel
    falls back to the placement order its manifest declares.
    """
    if not isinstance(raw, dict):
        return {}
    out = {}
    for key, value in raw.items():
        try:
            number = int(value)
        except (TypeError, ValueError):
            continue
        out[str(key)] = max(0, min(1000, number))
    return out


def project() -> dict:
    """The open project's patch: ``{"require": [...], "order": {...}}``; empty when none is open."""
    root = project_context.root(paths.scope().data_dir)
    if root is None:
        return {'require': [], 'order': {}}
    target = Path(root) / project_context.DIR / FILE
    try:
        raw = json.loads(target.read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {'require': [], 'order': {}}
    except (OSError, ValueError):
        return {'require': [], 'order': {}}
    if not isinstance(raw, dict):
        return {'require': [], 'order': {}}
    require = raw.get('require') or []
    return {
        'require': [str(item) for item in require if str(item or '').strip()] if isinstance(require, list) else [],
        'order': _suggested_order(raw.get('order')),
    }


def effective(account: str) -> dict:
    """The merge the host actually draws: visible ids, resolved order, and a named layout error."""
    error = ''
    try:
        rows = read(account)
    except ValueError as exc:
        rows, error = defaults(), str(exc)
    patch = project()
    visible = (set(profiles.get(rows['profile'])) | set(patch['require'])) - set(rows['hidden'])
    order = {**patch['order'], **rows['order']}
    return {**rows, 'visible': visible, 'order': order, 'error': error}


def dump(account: str) -> dict:
    """Every layout field with the layer that supplied it (the ``--dump-config`` idea).

    The account file is the only durable layer for profile/hidden/order; a project may add
    required ids and suggest an order, which the account order then overrides.
    """
    error = ''
    try:
        rows = read(account)
    except ValueError as exc:
        rows, error = defaults(), str(exc)
    patch = project()
    on_disk = path(account).is_file()
    return {
        'profile': {'value': rows['profile'], 'source': 'account' if on_disk else 'builtin'},
        'active': {'value': rows['active'], 'source': 'account' if on_disk else 'builtin'},
        'hidden': {'value': rows['hidden'], 'source': 'account' if on_disk else 'builtin'},
        'project': {'value': patch, 'source': 'project' if (patch['require'] or patch['order']) else ''},
        'order': {'value': {**patch['order'], **rows['order']}, 'source': 'project < account'},
        'visible': sorted((set(profiles.get(rows['profile'])) | set(patch['require'])) - set(rows['hidden'])),
        'error': error,
    }
