"""The installed-plugin ledger: one JSON object per account, written atomically.

The old ledger lived in ``ai.db`` preferences under a machine pseudo-account. Panels are an
account-level product capability, so the rows move to ``<account>/plugins.json``; the one-time
import runs from the engine, which is the only caller that still holds the old store.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from runtime import paths

FILE = 'plugins.json'
#: More packs than a person can reason about; the bound also keeps a hand-edited file small.
MAX_ROWS = 100
#: The key the pre-panel ledger used. Kept here so the one-time import has one spelling.
LEGACY_KEY = ('__machine__', 'plugins.installed')


def path(account: str) -> Path:
    return Path(paths.for_account(account).data_dir) / FILE


def read(account: str) -> dict:
    """The account's rows; a corrupt file is refused by name, never silently treated as empty."""
    target = path(account)
    try:
        raw = target.read_text(encoding='utf-8')
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise ValueError(f'plugin ledger is unreadable: {exc}') from exc
    try:
        rows = json.loads(raw)
    except ValueError as exc:
        raise ValueError('plugin ledger is not JSON') from exc
    if not isinstance(rows, dict):
        raise ValueError('plugin ledger is not an object')
    return rows


def write(account: str, rows: dict) -> None:
    if len(rows) > MAX_ROWS:
        raise ValueError(f'plugin ledger is limited to {MAX_ROWS} packs')
    target = path(account)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + '.tmp')
    tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(tmp, target)


def migrate_legacy(store, account: str) -> None:
    """Move the pre-panel ledger once; a failed import leaves the old row where it was.

    ``store`` is the engine's store object (it has ``get_pref``/``set_pref``). This package never
    imports the engine: the caller passes the store it already holds, and the new ledger wins a
    collision because it is the one later installs wrote.
    """
    if store is None:
        return
    try:
        raw = store.get_pref(LEGACY_KEY[0], LEGACY_KEY[1], '')
    except Exception:
        return
    if not str(raw or '').strip():
        return
    try:
        legacy = json.loads(raw)
    except ValueError:
        return
    if not isinstance(legacy, dict):
        return
    current = read(account)
    merged = {**legacy, **current}
    try:
        write(account, merged)
    except (OSError, ValueError):
        return
    try:
        store.set_pref(LEGACY_KEY[0], LEGACY_KEY[1], '')
    except Exception:
        return
