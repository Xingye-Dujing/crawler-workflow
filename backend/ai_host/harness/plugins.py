"""Installed plugin packs: validated data, machine-level ownership, reversible enable.

The manifest contract is the product's own (``extensions.manifest``), not a second copy: id, version,
api and permissions are checked there. What this module adds is the install ledger (one JSON row in
the machine preferences, exactly where the old engine kept it, so an existing install survives), the
built-in collision check, and the overlays the harness reads.

Three kinds activate, all without executing code:

* ``skill-pack`` — declarative skills rendered beside the built-ins;
* ``tool-pack`` — declared HTTP tools bound per turn (``ai.plugin_tools``);
* ``mcp-server`` — a remote MCP endpoint whose ``tools/list`` is discovered at install and whose
  tools are called per turn (``ai.mcp_client``);
* ``provider-pack`` — an OpenAI-compatible endpoint plus its models, resolved from this account's
  ledger by the chat door and the picker (``ai.plugin_providers``).

A ``code`` plugin needs a loader that executes third-party code and is local/admin only; it is
refused by name.
"""

from __future__ import annotations

import json
from dataclasses import replace

from ai import skills as product_skills
from ai.providers.registry import PROVIDERS
from ai.tools import TOOLS
from ai.types import SkillSpec
from extensions.manifest import validate_manifest

from ai_host.harness.errors import HarnessError

_KEY = ('__machine__', 'plugins.installed')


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


def _declared_tools(manifest: dict, row: dict | None = None) -> set[str]:
    """Every tool name a pack would add: declared HTTP tools plus a server's discovered tools."""
    names = {str(tool.get('name') or '') for tool in manifest.get('tools') or () if isinstance(tool, dict)}
    for tool in (row or {}).get('mcp_tools') or ():
        if isinstance(tool, dict):
            names.add(str(tool.get('name') or ''))
    names.discard('')
    return names


def _check_conflicts(manifest: dict, rows: dict, mcp_tools: list | None = None, code=None) -> None:
    builtin_skills = set(product_skills.BUILTIN)
    if code is not None:
        for identifier in code.skills:
            if identifier in builtin_skills:
                raise HarnessError(
                    'plugin.builtinConflict', kind='refused', key='plugin.builtinConflict', detail=identifier
                )
    for skill in manifest.get('skills') or ():
        identifier = str(skill.get('id') or '')
        if identifier in product_skills.BUILTIN:
            raise HarnessError(
                'plugin.builtinConflict', kind='refused', key='plugin.builtinConflict', detail=identifier
            )
    taken: set[str] = set(TOOLS)
    for row in rows.values():
        taken |= _declared_tools(_manifest(row), row)
    if code is not None:
        taken |= set(code.tools)
    for name in _declared_tools(manifest, {'mcp_tools': mcp_tools or []}):
        if name in taken:
            raise HarnessError('plugin.builtinConflict', kind='refused', key='plugin.builtinConflict', detail=name)
    taken_providers = set(PROVIDERS)
    for row in rows.values():
        for provider in _manifest(row).get('providers') or ():
            taken_providers.add(str(provider.get('id') or ''))
    if code is not None:
        taken_providers |= set(code.providers)
    for provider in manifest.get('providers') or ():
        identifier = str(provider.get('id') or '')
        if identifier in taken_providers:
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
        # What a remote server declared when it was installed; empty for every other kind. The panel
        # shows these names, and a re-install is what refreshes them (the ledger is the cached list).
        'mcp_tools': list(row.get('mcp_tools') or []),
    }


def list_installed(store) -> list[dict]:
    return [public(row) for row in _read(store).values()]


def install(store, payload: dict, account: str) -> dict:
    try:
        manifest = validate_manifest(payload)
    except ValueError as exc:
        raise HarnessError(str(exc), kind='refused', key='plugin.invalid', detail=str(exc)) from exc
    rows = _read(store)
    if manifest.id in rows:
        raise HarnessError('plugin.duplicate', kind='refused', key='plugin.duplicate', detail=manifest.id)
    discovered: list[dict] = []
    if manifest.kind == 'mcp-server':
        discovered = _discover(manifest.raw)
    code = _load_code(manifest, account)
    _check_conflicts(manifest.to_dict(), rows, discovered, code)
    rows[manifest.id] = {
        'id': manifest.id,
        'manifest': json.dumps(manifest.raw, ensure_ascii=False),
        'enabled': True,
        'account': str(account or 'default'),
        **({'mcp_tools': discovered} if manifest.kind == 'mcp-server' else {}),
    }
    _write(store, rows)
    return public(rows[manifest.id])


def _load_code(manifest, account: str):
    """A local code plugin's contributions, loaded once at install so a broken file fails here.

    Cloud mode refuses the kind by name; the route additionally refuses a non-administrator before
    this is reached, because the file runs in this process with this user's rights.
    """
    if manifest.kind != 'code':
        return None
    from core.config import Config

    if Config.CLOUD_MODE:
        raise HarnessError(
            'plugin.codeCloudRefused', kind='capability', key='plugin.codeCloudRefused', detail=manifest.id
        )
    from ai_host.harness import code_plugins

    try:
        path = code_plugins.resolve(code_plugins.root_for(account), manifest.entry)
        return code_plugins.load(path, manifest.id)
    except ValueError as exc:
        raise HarnessError('plugin.codeFailed', kind='refused', key='plugin.codeFailed', detail=str(exc)) from exc


def _discover(manifest: dict) -> list[dict]:
    """Ask one remote MCP server for its tools; an unreachable or empty server is refused by name."""
    from ai import mcp_client

    try:
        tools = mcp_client.list_tools(str(manifest.get('url') or ''))
    except Exception as exc:  # any handshake failure is one named refusal, never a stored empty pack
        raise HarnessError(
            'plugin.mcpUnreachable', kind='network', key='plugin.mcpUnreachable', detail=str(exc)[:200]
        ) from exc
    if not tools:
        raise HarnessError('plugin.mcpEmpty', kind='capability', key='plugin.mcpEmpty', detail=str(manifest.get('url')))
    return tools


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


def _code_registrars(store, account: str) -> list:
    """Enabled code plugins as ``(row, Registrar)``; a broken file is skipped with a console line.

    The account's plugin directory is resolved only when a code row is enabled: an account id that
    has no such tree must not be touched for a declarative pack.
    """
    from ai_host.harness import code_plugins

    rows = [
        row for row in _read(store).values() if row.get('enabled') and str(_manifest(row).get('kind') or '') == 'code'
    ]
    if not rows:
        return []
    root = code_plugins.root_for(account)
    return [(row, code_plugins.contributions(root, str(row.get('id') or ''), _manifest(row))) for row in rows]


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
    for row, registrar in _code_registrars(store, account):
        for identifier, skill in registrar.skills.items():
            if identifier in product_skills.BUILTIN or identifier in overlay:
                continue
            overlay[identifier] = replace(skill, account=str(row.get('account') or account or 'default'))
    return overlay


def tool_overlay(store, account: str) -> dict:
    """Enabled tool packs and remote MCP servers as the ``ToolSpec``s one turn may call.

    Names a built-in or a sibling pack already owns are skipped here as well as refused at install:
    the ledger is machine preferences, and a hand-edited row must not shadow a product tool.
    """
    from ai import plugin_tools

    overlay: dict = {}
    for row in _read(store).values():
        if not row.get('enabled'):
            continue
        manifest = _manifest(row)
        kind = str(manifest.get('kind') or '')
        if kind == 'tool-pack':
            for entry in manifest.get('tools') or ():
                name = str((entry or {}).get('name') or '')
                if not name or name in TOOLS or name in overlay:
                    continue
                overlay[name] = plugin_tools.build(entry)
        elif kind == 'mcp-server':
            url = str(manifest.get('url') or '')
            for entry in row.get('mcp_tools') or ():
                name = str((entry or {}).get('name') or '')
                if not name or name in TOOLS or name in overlay:
                    continue
                overlay[name] = plugin_tools.build_mcp(url, entry)
    for _row, registrar in _code_registrars(store, account):
        for name, spec in registrar.tools.items():
            if name in TOOLS or name in overlay:
                continue
            overlay[name] = spec
    return overlay


def tool_signature(store, account: str) -> tuple:
    """What the tool overlay currently holds, for a graph cache that must notice an install."""
    return tuple(sorted(tool_overlay(store, account)))


def provider_overlay(store, account: str) -> dict:
    """Enabled provider packs as ``{provider_id: Provider}`` for THIS account's picker."""
    from ai import plugin_providers

    overlay = {}
    for row in _read(store).values():
        if not row.get('enabled'):
            continue
        manifest = _manifest(row)
        if str(manifest.get('kind') or '') != 'provider-pack':
            continue
        for entry in manifest.get('providers') or ():
            identifier = str((entry or {}).get('id') or '')
            if not identifier or identifier in PROVIDERS or identifier in overlay:
                continue
            overlay[identifier] = plugin_providers.build(entry)
    for _row, registrar in _code_registrars(store, account):
        for identifier, provider in registrar.providers.items():
            if identifier in PROVIDERS or identifier in overlay:
                continue
            overlay[identifier] = provider
    return overlay


def provider_for(store, provider_id: str, account: str):
    """The plugin provider with this id for this account, or ``None`` (the product catalog answers)."""
    return provider_overlay(store, account).get(str(provider_id or '').strip())
