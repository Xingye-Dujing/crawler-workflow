"""The owner's pre-turn consent for one external-agent turn, held only while it runs.

The panel asks for a scope before the turn starts (read / project / full). An external agent cannot
answer this product's approval cards — it has no human on that side — so the choice is the consent,
and it must travel with the turn rather than with the process: a turn that has ended (or never
started) arms nothing, and a forged ``X-Cixi-Turn`` finds an empty registry.

In-process on purpose: the MCP server is served by this same process, so the surface asks this
module, not a token a caller could replay later.
"""

from __future__ import annotations

import threading

SCOPES = ('read', 'project', 'full')

_SCOPES: dict[str, str] = {}
_LOCK = threading.Lock()


def arm(turn_id: str, chosen: str) -> None:
    """Give one turn its scope; called when the agent process starts streaming."""
    key = str(turn_id or '')
    if not key:
        return
    with _LOCK:
        _SCOPES[key] = str(chosen or 'read') if str(chosen or '') in SCOPES else 'read'


def scope(turn_id: str) -> str:
    """The scope armed for ``turn_id``, or ``''`` when this turn is not running."""
    with _LOCK:
        return _SCOPES.get(str(turn_id or ''), '')


def forget(turn_id: str) -> None:
    with _LOCK:
        _SCOPES.pop(str(turn_id or ''), None)
