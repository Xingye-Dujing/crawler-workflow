"""Which canvas file the browser has open.

The canvas state lives in the browser (``workflow.currentFile`` plus a localStorage draft); the
assistant, the tools and an MCP client run on the server. Without this record they could only
LIST saved workflows and guess, which is exactly what "我当前打开的是哪个工作流" answered with a
list. The page reports its identity here whenever it opens, saves or selects on the canvas, so one
small per-account file is the server's answer to "what is open right now".

Only identity and the unsaved draft are stored — never the saved file's body, which the workflow
manager remains the owner of.
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
import time

from runtime import paths

#: A draft larger than this is not a canvas this feature should carry; the browser keeps it and the
#: server falls back to the saved file. 8 MB is several times the largest real workflow here.
MAX_DRAFT_BYTES = 8 * 1024 * 1024


def _file() -> str:
    return os.path.join(paths.active().data_dir, 'ai_active_workflow.json')


def _clean_text(value, limit: int = 200) -> str:
    return str(value or '').strip()[:limit]


def save(payload: dict) -> dict:
    """Record the open canvas. A malformed draft is dropped, not allowed to poison the file."""
    draft = payload.get('draft') if isinstance(payload, dict) else None
    if draft is not None and not isinstance(draft, dict):
        draft = None
    if draft is not None:
        try:
            if len(json.dumps(draft, ensure_ascii=False)) > MAX_DRAFT_BYTES:
                draft = None
        except (TypeError, ValueError):
            draft = None
    record = {
        'file': _clean_text(payload.get('file')),
        'name': _clean_text(payload.get('name')),
        'dirty': bool(payload.get('dirty')),
        'selected_node': _clean_text(payload.get('selected_node'), 120),
        'nodes': int(payload.get('nodes') or 0),
        'draft': draft,
        'reported_at': time.time(),
    }
    # The four states the assistant must tell apart, derived here so a page cannot invent a fifth:
    #   new     — a blank canvas nobody saved
    #   unsaved — a canvas with no file yet (a new one after edits, or an AI draft that was loaded)
    #   opened  — a saved file on screen, untouched since it was opened/saved
    #   edited  — a saved file with unsaved edits
    if not record['file']:
        record['state'] = 'unsaved' if record['dirty'] else 'new'
    else:
        record['state'] = 'edited' if record['dirty'] else 'opened'
    path = _file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle, tmp = tempfile.mkstemp(prefix='.active-workflow-', suffix='.json', dir=os.path.dirname(path))
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as stream:
            json.dump(record, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return record


def read() -> dict:
    """The last report, or an empty record when this page has never reported one."""
    try:
        with open(_file(), encoding='utf-8') as stream:
            record = json.load(stream)
    except (OSError, ValueError):
        return {}
    return record if isinstance(record, dict) else {}


def clear() -> None:
    with contextlib.suppress(OSError):
        os.unlink(_file())
