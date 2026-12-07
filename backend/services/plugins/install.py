"""Install, enable and remove one declarative plugin pack.

The manifest contract is the product's own (``extensions.manifest``), not a second copy: id,
version, api and permissions are checked there. What this module adds is the built-in collision
check, the install ledger and the overlays the engine reads.

Four kinds activate without executing code (``skill-pack``, ``tool-pack``, ``mcp-server``,
``provider-pack``); a ``code`` plugin needs a loader that executes third-party code and is
local/admin only.
"""

from __future__ import annotations

import json
from dataclasses import replace

from ai import skills as product_skills
from ai.providers.registry import PROVIDERS
from ai.tools import TOOLS
from ai.types import SkillSpec
from extensions.manifest import validate_manifest

from services.plugins import ledger
from services.plugins.errors import PluginError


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
                raise PluginError('plugin.builtinConflict', detail=identifier)
    for skill in manifest.get('skills') or ():
        identifier = str(skill.get('id') or '')
        if identifier in builtin_skills:
            raise PluginError('plugin.builtinConflict', detail=identifier)
    taken: set[str] = set(TOOLS)
    for row in rows.values():
        taken |= _declared_tools(_manifest(row), row)
    if code is not None:
        taken |= set(code.tools)
    for name in _declared_tools(manifest, {'mcp_tools': mcp_tools or []}):
        if name in taken:
            raise PluginError('plugin.builtinConflict', detail=name)
    taken_providers = set(PROVIDERS)
    for row in rows.values():
        for provider in _manifest(row).get('providers') or ():
            taken_providers.add(str(provider.get('id') or ''))
    if code is not None:
        taken_providers |= set(code.providers)
    for provider in manifest.get('providers') or ():
        identifier = str(provider.get('id') or '')
        if identifier in taken_providers:
            raise PluginError('plugin.builtinConflict', detail=identifier)
    from capabilities_kernel import panel as panel_contract

    taken_panels = {item.id for item in panel_contract.manifests()}
    for row in rows.values():
        for entry in _manifest(row).get('panels') or ():
            if isinstance(entry, dict):
                taken_panels.add(str(entry.get('id') or ''))
    for entry in manifest.get('panels') or ():
        identifier = str((entry or {}).get('id') or '')
        if identifier in taken_panels:
            raise PluginError('plugin.builtinConflict', detail=identifier)


def list_installed(account: str) -> list[dict]:
    return [public(row) for row in ledger.read(account).values()]


def _changed(plugin_id: str) -> None:
    """Tell a watching panel host that the map moved; the island refetches its boot map.

    Imported here because ``panel_host`` reads this package for installed rows, and the bus itself
    is a plain in-process fan-out: no store, no queue on disk, nothing to clean up.
    """
    from panel_host import events

    events.publish(plugin_id)


def install_refusal(kind: str) -> str:
    """The ONE authority rule for installing a pack: '' allows it, else the refusal key.

    A skill pack only writes this account's own skill library, so any signed-in account may add
    one. Every other kind touches the machine (code, providers, tools, an MCP server, a panel), so
    it needs the local owner or an administrator. Both install doors ask this, never their own
    copy of the rule.
    """
    from runtime import policy

    if str(kind or '') == 'skill-pack' or policy.may_administer_machine():
        return ''
    return policy.machine_refusal_key()


def install(account: str, payload: dict) -> dict:
    try:
        manifest = validate_manifest(payload)
    except ValueError as exc:
        raise PluginError('plugin.invalid', detail=str(exc)) from exc
    rows = ledger.read(account)
    if manifest.id in rows:
        raise PluginError('plugin.duplicate', detail=manifest.id)
    discovered: list[dict] = []
    if manifest.kind == 'mcp-server':
        discovered = _discover(manifest.raw)
    code = _load_code(manifest, account)
    _load_client(manifest, account)
    _check_conflicts(manifest.to_dict(), rows, discovered, code)
    rows[manifest.id] = {
        'id': manifest.id,
        'manifest': json.dumps(manifest.raw, ensure_ascii=False),
        'enabled': True,
        'account': str(account or 'default'),
        **({'mcp_tools': discovered} if manifest.kind == 'mcp-server' else {}),
    }
    ledger.write(account, rows)
    _changed(manifest.id)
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
        raise PluginError('plugin.codeCloudRefused', kind='capability', detail=manifest.id)
    from services.plugins import code

    try:
        path = code.resolve(code.root_for(account), manifest.entry)
        return code.load(path, manifest.id)
    except ValueError as exc:
        raise PluginError('plugin.codeFailed', detail=str(exc)) from exc


def _load_client(manifest, account: str) -> None:
    """A panel pack's browser half: local/admin only, and it must exist before it is installed.

    The client half is JavaScript that runs in the page under this origin, so it is the same kind
    of trust as a code plugin; a data-only panel pack needs none of this.
    """
    clients = [
        str(entry.get('client') or '')
        for entry in manifest.panels
        if isinstance(entry, dict) and str(entry.get('renderer') or '') == 'client'
    ]
    if not clients:
        return
    from core.config import Config

    if Config.CLOUD_MODE:
        raise PluginError('plugin.codeCloudRefused', kind='capability', detail=manifest.id)
    from runtime import policy

    if not policy.may_administer_machine():
        raise PluginError(policy.machine_refusal_key(), kind='refused', detail=manifest.id)
    from services.plugins import code

    root = code.root_for(account)
    for client in clients:
        try:
            code.resolve(root, client, suffix='.js')
        except ValueError as exc:
            raise PluginError('plugin.codeFailed', detail=str(exc)) from exc


def _discover(manifest: dict) -> list[dict]:
    """Ask one remote MCP server for its tools; an unreachable or empty server is refused by name."""
    from ai import mcp_client

    try:
        tools = mcp_client.list_tools(str(manifest.get('url') or ''))
    except Exception as exc:  # any handshake failure is one named refusal, never a stored empty pack
        raise PluginError('plugin.mcpUnreachable', kind='network', detail=str(exc)[:200]) from exc
    if not tools:
        raise PluginError('plugin.mcpEmpty', kind='capability', detail=str(manifest.get('url')))
    return tools


def toggle(account: str, plugin_id: str, enabled: bool) -> dict:
    rows = ledger.read(account)
    row = rows.get(str(plugin_id or ''))
    if row is None:
        raise PluginError('plugin.unknown', kind='not_found', detail=str(plugin_id))
    row['enabled'] = bool(enabled)
    row['account'] = str(row.get('account') or account or 'default')
    ledger.write(account, rows)
    _changed(str(plugin_id or ''))
    return public(row)


def uninstall(account: str, plugin_id: str) -> bool:
    rows = ledger.read(account)
    if str(plugin_id or '') not in rows:
        return False
    rows.pop(str(plugin_id or ''), None)
    ledger.write(account, rows)
    _changed(str(plugin_id or ''))
    return True


def skill_specs(account: str) -> dict[str, SkillSpec]:
    """Enabled skill packs and code plugins as one account's overlay (the engine merges it)."""
    from services.plugins import code

    overlay: dict[str, SkillSpec] = {}
    rows = ledger.read(account)
    for row in rows.values():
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
    for row, registrar in _code_registrars(rows, account, code):
        for identifier, skill in registrar.skills.items():
            if identifier in product_skills.BUILTIN or identifier in overlay:
                continue
            overlay[identifier] = replace(skill, account=str(row.get('account') or account or 'default'))
    return overlay


def _code_registrars(rows: dict, account: str, code):
    """Enabled code plugins as ``(row, Registrar)``; a broken file is skipped with a console line."""
    selected = [row for row in rows.values() if row.get('enabled') and str(_manifest(row).get('kind') or '') == 'code']
    if not selected:
        return []
    root = code.root_for(account)
    return [(row, code.contributions(root, str(row.get('id') or ''), _manifest(row))) for row in selected]


def tool_overlay(account: str) -> dict:
    """Enabled tool packs and remote MCP servers as the ``ToolSpec``s one turn may call."""
    from ai import plugin_tools

    from services.plugins import code

    overlay: dict = {}
    rows = ledger.read(account)
    for row in rows.values():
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
    for _row, registrar in _code_registrars(rows, account, code):
        for name, spec in registrar.tools.items():
            if name in TOOLS or name in overlay:
                continue
            overlay[name] = spec
    return overlay


def provider_overlay(account: str) -> dict:
    """Enabled provider packs as ``{provider_id: Provider}`` for THIS account's picker."""
    from ai import plugin_providers

    from services.plugins import code

    overlay = {}
    rows = ledger.read(account)
    for row in rows.values():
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
    for _row, registrar in _code_registrars(rows, account, code):
        for identifier, provider in registrar.providers.items():
            if identifier in PROVIDERS or identifier in overlay:
                continue
            overlay[identifier] = provider
    return overlay


def tool_signature(account: str) -> tuple:
    """What the tool overlay currently holds, for a graph cache that must notice an install."""
    return tuple(sorted(tool_overlay(account)))


def provider_for(account: str, provider_id: str):
    """The plugin provider with this id for this account, or ``None`` (the product catalog answers)."""
    return provider_overlay(account).get(str(provider_id or '').strip())
