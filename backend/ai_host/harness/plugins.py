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


def tool_signature(_store, account: str) -> tuple:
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


def install(_store, payload: dict, account: str) -> dict:
    from ai_host.harness.errors import HarnessError
    from services.plugins import PluginError

    try:
        return product_plugins.install(account, payload)
    except PluginError as exc:
        raise HarnessError(exc.key, kind=exc.kind, key=exc.key, detail=exc.detail) from exc


def toggle(_store, plugin_id: str, account: str, enabled: bool) -> dict:
    from ai_host.harness.errors import HarnessError
    from services.plugins import PluginError

    try:
        return product_plugins.toggle(account, plugin_id, enabled)
    except PluginError as exc:
        raise HarnessError(exc.key, kind=exc.kind, key=exc.key, detail=exc.detail) from exc


def uninstall(_store, plugin_id: str, account: str = 'default') -> bool:
    from ai_host.harness.errors import HarnessError
    from services.plugins import PluginError

    try:
        return product_plugins.uninstall(account, plugin_id)
    except PluginError as exc:
        raise HarnessError(exc.key, kind=exc.kind, key=exc.key, detail=exc.detail) from exc
