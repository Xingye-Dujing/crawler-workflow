"""The runtime catalogue: which external agents this build can drive, and why not.

The panel asks this module, never a list of its own. A runtime that is not installed answers with a
named reason and an install hint; nothing is guessed from a name, and nothing is silently hidden —
an entry that cannot run is still listed so the user learns what is missing.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time

from core import procs

from ai.agents import codebuddy, opencode
from ai.agents.spec import SCOPES
from ai.errors import AIError
from i18n import t

RUNTIMES = {spec.id: spec for spec in (opencode.SPEC, codebuddy.SPEC)}

#: Stable order for the picker: the one verified on this box first, then the subscription CLI.
ORDER = ('opencode', 'codebuddy')

#: A version probe starts a Node process; it is re-asked at most this often per runtime.
PROBE_TTL = 60.0
_PROBE: dict[str, tuple[float, dict]] = {}
_LOCK = threading.Lock()


def get(runtime_id: str):
    key = str(runtime_id or '').strip()
    spec = RUNTIMES.get(key)
    if spec is None:
        raise AIError('ai.runtimeUnknown', kind='bad_request', runtime=key)
    return spec


def resolve(spec) -> str:
    """The program to start: the user's override first, then PATH. Empty when absent."""
    override = str(os.environ.get(spec.env_bin) or '').strip() if spec.env_bin else ''
    if override and os.path.isfile(override):
        return override
    return shutil.which(spec.command) or ''


def argv(spec, scope: str) -> list:
    """The full command line, with the resolved program in place of the bare name."""
    path = resolve(spec) or spec.command
    args = spec.argv('read' if str(scope or '') not in SCOPES else scope)
    return [path, *args[1:]]


def _version(path: str) -> str:
    try:
        result = subprocess.run(
            [path, '--version'],
            capture_output=True,
            timeout=10,
            check=False,
            **procs.popen_kwargs(),
        )
    except (OSError, subprocess.SubprocessError):
        return ''
    text = (result.stdout or b'').decode('utf-8', 'replace').strip().splitlines()
    return text[-1].strip()[:60] if text else ''


def probe(spec, *, fresh: bool = False) -> dict:
    """``{available, path, version, why_not_key}`` for one runtime, cached for a minute."""
    now = time.monotonic()
    with _LOCK:
        cached = _PROBE.get(spec.id)
        if cached is not None and not fresh and now - cached[0] < PROBE_TTL:
            return dict(cached[1])
    path = resolve(spec)
    version = _version(path) if path else ''
    row = {
        'available': bool(path),
        'path': path,
        'version': version,
        'why_not_key': '' if path else 'ai.runtimeMissing',
        'why_not_text': '' if path else _missing_text(spec),
    }
    with _LOCK:
        _PROBE[spec.id] = (now, dict(row))
    return row


def _missing_text(spec) -> str:
    return t('ai.runtimeMissing', runtime=spec.command, env=spec.env_bin)


def catalog(*, fresh: bool = False) -> list:
    """Every runtime the picker may show, each with its own availability answer."""
    from core.config import Config

    rows = []
    for key in ORDER:
        spec = RUNTIMES[key]
        item = spec.public()
        item.update(probe(spec, fresh=fresh))
        item['local_available'] = not (spec.local_only and Config.CLOUD_MODE)
        if spec.local_only and Config.CLOUD_MODE:
            item['why_not_key'] = 'ai.runtimeCloud'
            item['why_not_text'] = t('ai.runtimeCloud', runtime=spec.id)
        rows.append(item)
    return rows


def forget() -> None:
    """Forget the probed versions (a test, or a settings panel that just installed a CLI)."""
    with _LOCK:
        _PROBE.clear()
