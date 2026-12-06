"""Every page the visitor actually read, one line each, for as long as it is worth keeping.

An answer that says "I read this" must be checkable after the tab is closed, and a corpus the assistant
built must be able to name where every row came from. This ledger is that record: the final address,
the title, the wall verdict, the length and a SHA-256 of the text as it was read, with the time.

It is written by :func:`services.browser.page.visit` — the two paths that read a page on the user's
behalf (``browser_open`` and the collection walk). A search-result page is not an entry: it is a
signpost, not a source.

Two limits keep it from becoming an unreadable log: one file per account under the account's own
``ai_browser`` tree, and a size cap that keeps the newest lines when it is exceeded. A write failure is
swallowed — losing a ledger line must never lose the reading it describes.
"""

from __future__ import annotations

import json
import os
import threading
from datetime import UTC, datetime

from services.browser import session as browser_session

FILE_NAME = 'sources.jsonl'
#: Rewrite the file when it grows past this, keeping the newest :data:`KEEP_LINES`.
MAX_BYTES = 2_000_000
KEEP_LINES = 1000

_LOCK = threading.Lock()


def path_for(account: str) -> str:
    return os.path.join(browser_session.shot_dir(account), FILE_NAME)


def record(account: str, *, url: str, title: str = '', verdict: str = '', chars: int = 0, sha256: str = '') -> dict:
    """Append one source line; returns the entry written (and never raises)."""
    entry = {
        'url': str(url or '')[:2000],
        'title': str(title or '')[:300],
        'verdict': str(verdict or ''),
        'chars': int(chars or 0),
        'sha256': str(sha256 or ''),
        'fetched_at': datetime.now(UTC).strftime('%Y-%m-%dT%H:%M:%SZ'),
    }
    with _LOCK:
        path = path_for(account)
        try:
            os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
            with open(path, 'a', encoding='utf-8') as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + '\n')
        except OSError:
            return entry
        try:
            if os.path.getsize(path) > MAX_BYTES:
                _trim(path)
        except OSError:
            pass
    return entry


def read(account: str, limit: int = 20) -> list:
    """The newest *limit* entries, newest first; a malformed line is skipped, not fatal."""
    path = path_for(account)
    try:
        with open(path, encoding='utf-8') as handle:
            lines = handle.readlines()
    except OSError:
        return []
    rows = []
    for line in reversed(lines):
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and entry.get('url'):
            rows.append(entry)
        if len(rows) >= max(1, int(limit or 20)):
            break
    return rows


def _trim(path: str) -> None:
    """Keep the newest :data:`KEEP_LINES` lines, written through a temporary file."""
    with open(path, encoding='utf-8') as handle:
        lines = [line for line in handle if line.strip()]
    kept = lines[-KEEP_LINES:]
    temporary = path + '.tmp'
    with open(temporary, 'w', encoding='utf-8') as handle:
        handle.writelines(kept)
    os.replace(temporary, path)
