"""A per-(account, provider) circuit that survives one turn.

``open_stream`` retries a 429/5xx inside one request; what it cannot see is the NEXT turn. A gateway
that is down for a minute would be retried from scratch by every message the reader sends. This is
the small state that spans turns, keyed by the credentials and the endpoint, not by the process.

A cooldown is state, not a cache: it is compared with the clock at read time, so no sweeper runs and
a manual stop is not a special case. Only failures a retry can fix (rate limit, network, server)
open it; an auth/quota/model refusal is deterministic and never benches the provider — the next turn
with a fixed key must go straight through.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass

#: Consecutive retryable failures that open the circuit.
THRESHOLD = 3
#: How long a turn is refused before the provider is tried again, in seconds.
COOLDOWN = 60.0
#: The failure keys a retry could fix. A key not listed here is deterministic and never counted.
FAILURE_KEYS = frozenset({'ai.rateLimit', 'ai.network', 'ai.server'})

#: Injectable so a test can age the circuit without sleeping.
_clock = time.monotonic


@dataclass
class _State:
    failures: int = 0
    opened_at: float = 0.0


_STATE: dict[str, _State] = {}
_LOCK = threading.Lock()


def scope(account: str, provider_id: str) -> str:
    """One circuit per account and provider: a quota belongs to the key, not to the machine."""
    return f'{str(account or "default")}:{str(provider_id or "")}'


def remaining(key: str) -> float:
    """Seconds this circuit still refuses a turn; ``0`` means it is closed."""
    with _LOCK:
        state = _STATE.get(str(key or ''))
        if state is None or not state.opened_at:
            return 0.0
        left = COOLDOWN - (_clock() - state.opened_at)
        if left <= 0:
            _STATE.pop(str(key or ''), None)
            return 0.0
        return left


def record_success(key: str) -> None:
    with _LOCK:
        _STATE.pop(str(key or ''), None)


def record_failure(key: str, failure_key: str) -> None:
    """Count one failed turn; the third retryable failure in a row opens the circuit."""
    if str(failure_key or '') not in FAILURE_KEYS:
        return
    with _LOCK:
        state = _STATE.setdefault(str(key or ''), _State())
        state.failures += 1
        if state.failures >= THRESHOLD:
            state.opened_at = _clock()


def note_event(account: str, provider_id: str, event: dict) -> None:
    """Read one finished turn's terminal event; a turn still in flight changes nothing.

    Keeping the meaning here means the service only forwards its event, and a future caller (a
    second transport, a scheduled turn) reaches the same verdict without copying this rule.
    """
    kind = str(event.get('type') or '')
    if kind == 'done':
        record_success(scope(account, provider_id))
    elif kind == 'error' and event.get('key'):
        record_failure(scope(account, provider_id), str(event.get('key') or ''))


def reset_for_tests() -> None:
    with _LOCK:
        _STATE.clear()
