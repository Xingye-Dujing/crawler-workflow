"""Installed plugin packs: data first, one reversible ledger per account.

A plugin is a product capability, not an engine feature: the engine only reads the overlays this
package answers. Everything here is declarative except a local ``code`` plugin, which is why that
kind is local/admin only and refused by name on a cloud host.
"""

from services.plugins.errors import PluginError
from services.plugins.install import (
    install,
    install_refusal,
    list_installed,
    provider_for,
    provider_overlay,
    skill_specs,
    toggle,
    tool_overlay,
    tool_signature,
    uninstall,
)
from services.plugins.ledger import migrate_legacy
from services.plugins.ledger import read as rows

__all__ = [
    'PluginError',
    'install',
    'install_refusal',
    'list_installed',
    'migrate_legacy',
    'provider_for',
    'provider_overlay',
    'rows',
    'skill_specs',
    'toggle',
    'tool_overlay',
    'tool_signature',
    'uninstall',
]
