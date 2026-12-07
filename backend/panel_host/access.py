"""Which panels are on for an account, and the one kernel hook that makes it true everywhere.

A panel owns the tools, skills, operations and prompt paragraph it declares. Disabling it withdraws
all of them together — the CLI and MCP see the same refusal as the UI, so "off" cannot mean "hidden
but still used".
"""

from __future__ import annotations

from i18n import t
from panel_host import catalog


def environment() -> dict:
    """The host verdict, read once per call so a test that repoints the config agrees."""
    from ai.environment import capabilities, kind

    return {'kind': kind(), 'capabilities': capabilities()}


def _owners(account: str) -> tuple[dict, dict, dict, dict]:
    tools: dict[str, str] = {}
    skills: dict[str, str] = {}
    operations: dict[str, set[str]] = {}
    context: dict[str, str] = {}
    for manifest in catalog.manifests(account):
        for name in manifest.tools:
            tools[name] = manifest.id
        for name in manifest.skills:
            skills[name] = manifest.id
        for operation_id in (*manifest.resources, *manifest.actions):
            operations.setdefault(operation_id, set()).add(manifest.id)
        if manifest.context_key:
            context[manifest.id] = manifest.context_key
    return tools, skills, operations, context


def enabled(account: str = '') -> dict[str, dict]:
    """The panels whose capabilities are on, all hosts, keyed by panel id."""
    boot = catalog.boot(account, '', environment())
    return {item['id']: item for item in boot['entries'] if not item.get('withheld')}


def disabled_tools(account: str = '') -> set[str]:
    tools, _skills, _operations, _context = _owners(account)
    live = enabled(account)
    return {name for name, panel_id in tools.items() if panel_id not in live}


def disabled_skills(account: str = '') -> set[str]:
    _tools, skills, _operations, _context = _owners(account)
    live = enabled(account)
    return {name for name, panel_id in skills.items() if panel_id not in live}


def context_lines(account: str = '') -> list[str]:
    """The prompt paragraphs enabled panels contribute, bounded per panel."""
    _tools, _skills, _operations, context = _owners(account)
    live = enabled(account)
    lines = []
    for panel_id, key in context.items():
        if panel_id not in live:
            continue
        text = str(t(key) or '').strip()
        if text and text != key:
            lines.append(text[:2000])
    return lines


def install_gate() -> None:
    """Install the one hook ``operations.run`` asks before it executes a panel-owned operation."""
    from capabilities_kernel import operations

    operations.set_access_gate(gate)


def gate(operation, _args: dict, ctx: dict) -> str:
    """A named refusal when the operation's panel is off for this account, else an empty string."""
    account = str((ctx or {}).get('account') or 'default')
    _tools, _skills, owners, _context = _owners(account)
    owning = owners.get(str(getattr(operation, 'id', '') or '')) or set()
    if not owning:
        return ''
    live = enabled(account)
    if owning & set(live):
        return ''
    return t('panel.disabled', panel=sorted(owning)[0])
