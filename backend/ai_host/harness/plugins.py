"""Installed plugin overlays as the harness reads them.

The ledger and the install rules live in ``services.plugins``: a plugin is a product capability,
not an engine feature. This module keeps the names the harness already calls, performs the one-time
legacy import when it is handed the old store, and returns the overlay tables a turn binds.
"""

from __future__ import annotations

from services import plugins as product_plugins


def _migrate(store, account: str) -> None:
    product_plugins.migrate_legacy(store, account)


def skill_overlay(store, account: str) -> dict:
    _migrate(store, account)
    return product_plugins.skill_specs(account)


def tool_overlay(store, account: str) -> dict:
    _migrate(store, account)
    return product_plugins.tool_overlay(account)


def tool_signature(store, account: str) -> tuple:
    return product_plugins.tool_signature(account)


def provider_overlay(store, account: str) -> dict:
    _migrate(store, account)
    return product_plugins.provider_overlay(account)


def provider_for(store, provider_id: str, account: str):
    _migrate(store, account)
    return product_plugins.provider_for(account, provider_id)


def list_installed(store, account: str = 'default') -> list[dict]:
    _migrate(store, account)
    return product_plugins.list_installed(account)


def install(store, payload: dict, account: str) -> dict:
    return product_plugins.install(account, payload)


def toggle(store, plugin_id: str, account: str, enabled: bool) -> dict:
    return product_plugins.toggle(account, plugin_id, enabled)


def uninstall(store, plugin_id: str, account: str = 'default') -> bool:
    return product_plugins.uninstall(account, plugin_id)
