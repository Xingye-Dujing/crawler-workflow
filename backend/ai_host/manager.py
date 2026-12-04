"""One harness workspace per account, in its own directory.

The manager caches one host per account (cheap, stateless) and returns a fresh facade; the facade
owns the turn verbs and the store reads, so there is no engine object to construct or close here.
"""

from __future__ import annotations

import threading
from pathlib import Path

from runtime import paths

from ai_host.adapter import CaiXiHuiHost
from ai_host.harness.workspace import HarnessWorkspace


class WorkspaceManager:
    def __init__(self, root: str | Path | None = None):
        self._root = Path(root) if root else None
        self._lock = threading.RLock()
        self._hosts: dict[str, CaiXiHuiHost] = {}

    def directory(self, account: str) -> Path:
        account = account or 'default'
        if self._root is not None:
            return self._root / account
        # ``'default'`` is the local owner: ``paths.active()`` resolves that tree (and an account's
        # id resolves through ``for_user``); ``user_root('default')`` is not a valid account id.
        active = paths.active() if account == 'default' else paths.for_user(account)
        return Path(active.ai_db).parent / 'ai_workspace'

    def workspace(self, account: str = 'default'):
        account = account or 'default'
        with self._lock:
            host = self._hosts.get(account)
            if host is None:
                host = CaiXiHuiHost(data_dir=self.directory(account), lang='zh')
                self._hosts[account] = host
        return HarnessWorkspace(host, account)

    def close(self) -> None:
        with self._lock:
            self._hosts.clear()
