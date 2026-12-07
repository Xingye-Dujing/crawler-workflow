"""Panel change notifications: one bounded in-process fan-out for the SSE route.

A payload carries ids and revisions, never crawled text or file content — the same rule the monitor
channel follows. A slow reader loses events (its queue is bounded); it refetches the map on
reconnect, and the map's ``rev`` says whether anything moved.
"""

from __future__ import annotations

import contextlib
import queue
import threading

MAX_QUEUED = 32

_CLIENTS: set[queue.Queue] = set()
_LOCK = threading.Lock()


def subscribe() -> queue.Queue:
    client: queue.Queue = queue.Queue(maxsize=MAX_QUEUED)
    with _LOCK:
        _CLIENTS.add(client)
    return client


def unsubscribe(client: queue.Queue) -> None:
    with _LOCK:
        _CLIENTS.discard(client)


def publish(panel_id: str, rev: str = '') -> None:
    payload = {'panel': str(panel_id or ''), 'rev': str(rev or '')}
    with _LOCK:
        clients = list(_CLIENTS)
    for client in clients:
        with contextlib.suppress(queue.Full):
            client.put_nowait(payload)


def reset_for_tests() -> None:
    with _LOCK:
        _CLIENTS.clear()
