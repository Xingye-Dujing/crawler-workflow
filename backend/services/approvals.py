"""A local grant: the human's consent for one exact operation call.

An external host (ChatGPT, Codex, WorkBuddy) has no way to ask this machine's owner "may I run this?".
The operation layer therefore refuses a spending/destructive call **by name** and prints a digest of
the operation plus its arguments; the owner runs ``cixi approval grant <digest>`` on the machine, and
the next call with exactly those arguments is allowed. The digest binds the consent to THAT call —
another operation, or the same one over other data, needs its own grant — and the grant is single use
and short-lived, so consent cannot be replayed.

The store is one file per grant under ``<account>/approvals/``: creation uses ``open(..., 'x')`` and
consumption is the ``unlink`` of that file, so two consumers cannot both win without a lock — a lock
file, unlike this, has to be cleaned up after a crash.

Two other paths carry their own consent and never touch this store: ``cixi ... --yes`` (the owner's own
shell) and the built-in assistant's ``request_approval`` (the panel's card). Neither is writable by a
host that only speaks MCP, which is the property the whole mechanism rests on.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import secrets
import time
from datetime import UTC, datetime
from pathlib import Path

DIR = 'approvals'
TTL_SECONDS = 600
_DIGEST = re.compile(r'^[0-9a-f]{16}$')


def directory() -> Path:
    """``<account>/approvals/`` — resolved at CALL time, like every other account path."""
    from runtime import paths

    return Path(paths.scope().data_dir) / DIR


def digest(operation_id: str, args: dict) -> str:
    """A short, stable name for one operation + its arguments (``dry_run`` is not an input)."""
    payload = {key: value for key, value in (args or {}).items() if key != 'dry_run'}
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(f'{operation_id}\x00{canonical}'.encode()).hexdigest()[:16]


def grant(value: str, ttl: float | None = None) -> dict:
    """Allow the next call with this digest. Refuses anything that is not a digest."""
    text = str(value or '').strip().lower()
    if not _DIGEST.match(text):
        raise ValueError(f'not an approval digest: {value!r}')
    now = time.time()
    seconds = TTL_SECONDS if ttl is None else ttl
    entry = {
        'digest': text,
        'granted_at': datetime.now(UTC).isoformat(timespec='seconds'),
        'expires': now + max(0.0, float(seconds)),
        'nonce': secrets.token_hex(4),
    }
    target = directory() / f'{text}.json'
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f'{target.name}.tmp-{os.getpid()}')
    tmp.write_text(json.dumps(entry, ensure_ascii=False) + '\n', encoding='utf-8')
    os.replace(tmp, target)
    return entry


def consume(value: str) -> bool:
    """Take the grant for this digest, if one is live. Exactly one caller gets ``True``."""
    text = str(value or '').strip().lower()
    if not _DIGEST.match(text):
        return False
    target = directory() / f'{text}.json'
    try:
        entry = json.loads(target.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return False
    try:
        target.unlink()
    except OSError:
        return False
    return float((entry or {}).get('expires') or 0) > time.time()


def pending() -> list[dict]:
    """Live grants, newest first; an expired file is removed rather than listed."""
    found = []
    try:
        files = sorted(directory().glob('*.json'))
    except OSError:
        return []
    now = time.time()
    for path in files:
        try:
            entry = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if float((entry or {}).get('expires') or 0) <= now:
            with contextlib.suppress(OSError):
                path.unlink()
            continue
        found.append(entry)
    found.sort(key=lambda row: str(row.get('granted_at') or ''), reverse=True)
    return found
