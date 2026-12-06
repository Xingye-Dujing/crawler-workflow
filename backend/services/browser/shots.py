"""Where a screenshot goes, how it is addressed, and how long it stays.

A shot is a file, not a database row: the panel reads it through one route, the tool result carries
its id and size, and the file lives under the account's tree (``ai_browser/shots``). Nothing about
the bytes enters the transcript, which is the point — a full-page PNG base64'd into a tool result
would cost more context than the page it proves.

Retention is a count, not a clock: the newest ``ai_browser_shots`` files survive, older ones are
deleted when the next shot is taken. A directory that grows without a bound is how an "evidence"
feature becomes a disk leak.
"""

from __future__ import annotations

import os
import struct
import time
import uuid

from runtime import settings

from services.browser import session as browser_session
from services.browser.errors import BrowserError

SHOT_RE = r'^shot_[0-9a-f]{12}$'
SHOT_NAME = 'shot_'
DEFAULT_KEEP = 30


def _int_setting(key: str, fallback: int) -> int:
    try:
        return int(float(settings.get_setting(key)))
    except (KeyError, TypeError, ValueError):
        return int(fallback)


def _shots_dir(account: str) -> str:
    return os.path.join(browser_session.shot_dir(account), 'shots')


def size_of(data: bytes) -> tuple[int, int]:
    """``(width, height)`` read from the PNG header; ``(0, 0)`` when it is not a PNG."""
    if len(data) < 24 or data[:8] != b'\x89PNG\r\n\x1a\n':
        return 0, 0
    try:
        width, height = struct.unpack('>II', data[16:24])
    except struct.error:
        return 0, 0
    return int(width), int(height)


def save(data: bytes, account: str) -> dict:
    """Store one PNG and answer the reference the answer and the panel both use."""
    if not data:
        raise BrowserError('ai.browserShotEmpty')
    folder = _shots_dir(account)
    os.makedirs(folder, exist_ok=True)
    shot_id = SHOT_NAME + uuid.uuid4().hex[:12]
    path = os.path.join(folder, shot_id + '.png')
    with open(path, 'wb') as handle:
        handle.write(data)
    width, height = size_of(data)
    prune(account, _int_setting('ai_browser_shots', DEFAULT_KEEP))
    return {'id': shot_id, 'bytes': len(data), 'width': width, 'height': height}


def path_for(account: str, shot_id: str) -> str:
    """The file behind *shot_id* for *account*; a named refusal when it is gone or malformed."""
    name = str(shot_id or '').strip()
    if not name.startswith(SHOT_NAME) or len(name) != len(SHOT_NAME) + 12:
        raise BrowserError('ai.browserShotUnknown', kind='not_found', shot=name[:40])
    if any(ch not in '0123456789abcdef' for ch in name[len(SHOT_NAME) :]):
        raise BrowserError('ai.browserShotUnknown', kind='not_found', shot=name[:40])
    path = os.path.join(_shots_dir(account), name + '.png')
    if not os.path.isfile(path):
        raise BrowserError('ai.browserShotGone', kind='not_found', shot=name)
    return path


def prune(account: str, keep: int) -> int:
    """Delete all but the newest *keep* shots; return how many files were removed."""
    folder = _shots_dir(account)
    try:
        rows = [
            os.path.join(folder, entry)
            for entry in os.listdir(folder)
            if entry.endswith('.png') and entry.startswith(SHOT_NAME)
        ]
    except OSError:
        return 0
    if len(rows) <= max(1, int(keep)):
        return 0
    rows.sort(key=_mtime)
    removed = 0
    for path in rows[: len(rows) - max(1, int(keep))]:
        try:
            os.remove(path)
        except OSError:
            continue
        removed += 1
    return removed


def _mtime(path: str) -> float:
    try:
        return os.path.getmtime(path)
    except OSError:
        return time.time()
