"""Installed plugin packs: validated data, machine-level ownership, reversible enable.

The manifest contract is the product's own (``extensions.manifest``), not a second copy: id, version,
api and permissions are checked there. What this module adds is the install ledger (one JSON row in
the machine preferences, exactly where the old engine kept it, so an existing install survives), the
built-in collision check, and the skill overlay the harness reads.

Only ``skill-pack`` is activated here. A tool/provider pack needs a loader that executes or wires
third-party code at request time; pretending it is active because its row says "enabled" would be a
silent lie. Those kinds are refused by name until that loader exists.
"""

from __future__ import annotations

import json

from ai import skills as product_skills
from ai.providers.registry import PROVIDERS
from ai.tools import TOOLS
from ai.types import SkillSpec
from extensions.manifest import validate_manifest

from ai_host.harness.errors import HarnessError

_KEY = ('__machine__', 'plugins.installed')
ACTIVATABLE = frozenset({'skill-pack'})


def _read(store) -> dict:
    raw = store.get_pref(_KEY[0], _KEY[1], '{}')
    try:
        value = json.loads(raw)
        return value if isinstance(value, dict) else {}
    except (TypeError, ValueError):
        return {}


def _write(store, rows: dict) -> None:
    store.set_pref(_KEY[0], _KEY[1], json.dumps(rows, ensure_ascii=False))


def _manifest(row: dict) -> dict:
    try:
        return json.loads(row.get('manifest') or '{}')
    except (TypeError, ValueError):
        return {}


def _check_conflicts(manifest) -> None:
    for skill in manifest.get('skills') or ():
        identifier = str(skill.get('id') or '')
        if identifier in product_skills.BUILTIN:
            raise HarnessError(
                'plugin.builtinConflict', kind='refused', key='plugin.builtinConflict', detail=identifier
            )
    for tool in manifest.get('tools') or ():
        name = str(tool.get('name') or '')
        if name in TOOLS:
            raise HarnessError('plugin.builtinConflict', kind='refused', key='plugin.builtinConflict', detail=name)
    for provider in manifest.get('providers') or ():
        identifier = str(provider.get('id') or '')
        if identifier in PROVIDERS:
            raise HarnessError(
                'plugin.builtinConflict', kind='refused', key='plugin.builtinConflict', detail=identifier
            )


def public(row: dict) -> dict:
    return {
        'id': str(row.get('id') or ''),
        'manifest': _manifest(row),
        'enabled': bool(row.get('enabled')),
        'account': str(row.get('account') or ''),
        'activation': 'active' if row.get('enabled') else 'disabled',
    }


def list_installed(store) -> list[dict]:
    return [public(row) for row in _read(store).values()]


def install(store, payload: dict, account: str) -> dict:
    try:
        manifest = validate_manifest(payload)
    except ValueError as exc:
        raise HarnessError(str(exc), kind='refused', key='plugin.invalid', detail=str(exc)) from exc
    if manifest.kind not in ACTIVATABLE:
        raise HarnessError(
            'plugin.kindUnsupported',
            kind='capability',
            key='plugin.kindUnsupported',
            detail=manifest.kind,
        )
    rows = _read(store)
    if manifest.id in rows:
        raise HarnessError('plugin.duplicate', kind='refused', key='plugin.duplicate', detail=manifest.id)
    _check_conflicts(manifest.to_dict())
    rows[manifest.id] = {
        'id': manifest.id,
        'manifest': json.dumps(manifest.raw, ensure_ascii=False),
        'enabled': True,
        'account': str(account or 'default'),
    }
    _write(store, rows)
    return public(rows[manifest.id])


def toggle(store, plugin_id: str, account: str, enabled: bool) -> dict:
    rows = _read(store)
    row = rows.get(str(plugin_id or ''))
    if row is None:
        raise HarnessError('plugin.unknown', kind='not_found', key='plugin.unknown', detail=str(plugin_id))
    row['enabled'] = bool(enabled)
    row['account'] = str(row.get('account') or account or 'default')
    _write(store, rows)
    return public(row)


def uninstall(store, plugin_id: str) -> bool:
    rows = _read(store)
    if str(plugin_id or '') not in rows:
        return False
    rows.pop(str(plugin_id or ''), None)
    _write(store, rows)
    return True


def skill_overlay(store, account: str) -> dict:
    """Enabled skill packs as ``SkillSpec`` objects the harness renders beside the built-ins."""
    overlay: dict[str, SkillSpec] = {}
    for row in _read(store).values():
        if not row.get('enabled'):
            continue
        manifest = _manifest(row)
        if str(manifest.get('kind') or '') != 'skill-pack':
            continue
        for payload in manifest.get('skills') or ():
            identifier = str(payload.get('id') or '').strip()
            if not identifier or identifier in product_skills.BUILTIN:
                continue
            overlay[identifier] = SkillSpec(
                id=identifier,
                name_key=identifier,
                description_key=identifier,
                name=str(payload.get('name') or identifier),
                description=str(payload.get('description') or ''),
                prompt=str(payload.get('prompt') or ''),
                context=tuple(payload.get('context') or ('project',)),
                tools=tuple(payload.get('tools') or ()),
                keywords=tuple(payload.get('keywords') or ()),
                suggested=tuple(payload.get('suggested') or ()),
                builtin=False,
                account=str(row.get('account') or account or 'default'),
            )
    return overlay
