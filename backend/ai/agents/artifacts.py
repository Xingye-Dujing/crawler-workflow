"""Artifacts an external agent proposes, carried across the two processes of one turn.

The external agent reaches this product through the MCP server, which runs in a request thread of
the same process while the turn runs on its own thread. An artifact is a *proposal* the panel shows
with an Apply button, exactly like the built-in assistant's ``present_artifact``; it is never
applied by the agent itself.

The queue is bounded and keyed by turn: a runaway agent cannot grow it without limit, and a turn
that ends forgets it.
"""

from __future__ import annotations

import threading

#: More proposals than any turn needs; the oldest is dropped when it is reached.
MAX_PER_TURN = 12

_OFFERS: dict[str, list[dict]] = {}
_LOCK = threading.Lock()


def offer(turn_id: str, kind: str, payload: dict, summary: str = '') -> None:
    key = str(turn_id or '')
    if not key or not str(kind or '').strip():
        return
    with _LOCK:
        rows = _OFFERS.setdefault(key, [])
        if len(rows) >= MAX_PER_TURN:
            rows.pop(0)
        rows.append(
            {
                'kind': str(kind),
                'payload': dict(payload or {}),
                'summary': str(summary or ''),
            }
        )


def drain(turn_id: str) -> list:
    with _LOCK:
        return _OFFERS.pop(str(turn_id or ''), [])


def forget(turn_id: str) -> None:
    with _LOCK:
        _OFFERS.pop(str(turn_id or ''), None)
