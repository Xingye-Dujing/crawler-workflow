"""Which canvas file the browser has open.

The canvas state lives in the browser (``workflow.currentFile`` plus a localStorage draft); the
assistant, the tools and an MCP client run on the server. Without this record they could only
LIST saved workflows and guess, which is exactly what "我当前打开的是哪个工作流" answered with a
list. The page reports its identity here whenever it opens, saves or selects on the canvas, so one
small per-account file is the server's answer to "what is open right now".

Tabs and windows share this file and several may be open at once, so the record names ONE owner:
the page the user is looking at. A page reports ``client`` (its own id) and ``focused`` (whether
its window has focus); a focused report claims the record, and an unfocused page can only keep its
own already-claimed canvas fresh — it can never steal the record from the window in front of the
user. The other live pages are still kept as bounded summaries (``others``), because "you have an
empty canvas in front and a workflow in the other window" is the honest answer, and silence there
is what made the assistant call a file open on screen "空文件".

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

#: A page reports every 30 seconds, so a client silent this long is closed (or was throttled away):
#: its summary stops counting as "another live window". Two minutes covers a throttled background tab.
CLIENT_TTL = 120

#: How many live pages to remember. A handful is already unusual; the cap keeps the file small.
MAX_CLIENTS = 8

#: The id a page gets when it does not send one (a build older than the client field). It always
#: claims, so an older page keeps working exactly as it did before.
LEGACY_CLIENT = 'page'


def _file() -> str:
    return os.path.join(paths.active().data_dir, 'ai_active_workflow.json')


def _clean_text(value, limit: int = 200) -> str:
    return str(value or '').strip()[:limit]


def _summary(record: dict) -> dict:
    """One client's identity without its draft: the whole canvas stays with the active owner."""
    return {key: record.get(key) for key in ('file', 'name', 'state', 'dirty', 'nodes', 'reported_at', 'focused')}


def _fresh(row: dict, now: float) -> bool:
    try:
        return now - float(row.get('reported_at') or 0) <= CLIENT_TTL
    except (TypeError, ValueError):
        return False


def _load() -> dict:
    """The raw store: ``{active, active_client, clients}``, with the old flat file read as active."""
    try:
        with open(_file(), encoding='utf-8') as stream:
            data = json.load(stream)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    if 'active' in data or 'clients' in data:
        active = data.get('active') if isinstance(data.get('active'), dict) else {}
        clients = data.get('clients') if isinstance(data.get('clients'), dict) else {}
        return {'active': active, 'active_client': str(data.get('active_client') or ''), 'clients': clients}
    # A file written before several pages were tracked IS the active canvas.
    return {'active': data, 'active_client': '', 'clients': {}}


def _live(store: dict, now: float, active_client: str) -> list:
    """The other live canvases, newest first — the honest answer to "what else is open"."""
    rows = [
        dict(row, client=key)
        for key, row in (store.get('clients') or {}).items()
        if isinstance(row, dict)
        and key != active_client
        and _fresh(row, now)
        # A blank second window is not a canvas worth mentioning; the user's answer is this one.
        and (str(row.get('file') or '') or int(row.get('nodes') or 0))
    ]
    rows.sort(key=lambda row: float(row.get('reported_at') or 0), reverse=True)
    return [
        {
            'file': str(row.get('file') or ''),
            'name': str(row.get('name') or ''),
            'state': str(row.get('state') or ''),
            'dirty': bool(row.get('dirty')),
            'nodes': int(row.get('nodes') or 0),
        }
        for row in rows[:4]
    ]


def save(payload: dict) -> dict:
    """Record this page's canvas, and claim the record when the page is the one being looked at."""
    draft = payload.get('draft') if isinstance(payload, dict) else None
    if draft is not None and not isinstance(draft, dict):
        draft = None
    if draft is not None:
        try:
            if len(json.dumps(draft, ensure_ascii=False)) > MAX_DRAFT_BYTES:
                draft = None
        except (TypeError, ValueError):
            draft = None
    client = _clean_text(payload.get('client'), 80) or LEGACY_CLIENT
    # An old page sends no `focused` field, so it cannot say whether the user is looking at it. It
    # keeps the record only while no newer page has claimed one (see `claims` below) instead of
    # being dropped outright, so a tab that has not been refreshed yet still works.
    legacy = payload.get('focused') is None
    focused = False if legacy else bool(payload.get('focused'))
    record = {
        'file': _clean_text(payload.get('file')),
        'name': _clean_text(payload.get('name')),
        'dirty': bool(payload.get('dirty')),
        'selected_node': _clean_text(payload.get('selected_node'), 120),
        'nodes': int(payload.get('nodes') or 0),
        'draft': draft,
        'reported_at': time.time(),
        'client': client,
        'focused': focused,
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
    now = record['reported_at']
    store = _load()
    clients = {
        str(key): row for key, row in (store.get('clients') or {}).items() if isinstance(row, dict) and _fresh(row, now)
    }
    clients[client] = _summary(record)
    if len(clients) > MAX_CLIENTS:
        newest = sorted(clients.items(), key=lambda item: float(item[1].get('reported_at') or 0))
        clients = dict(newest[-MAX_CLIENTS:])
    active = store.get('active') or {}
    active_client = store.get('active_client') or ''
    # A focused page is the user's canvas. The page that already owns the record may keep it fresh
    # while unfocused (its window can lose focus without the user leaving it), and an owner that has
    # been silent past the TTL no longer holds it. Nothing else may claim it — that "else" is the
    # background empty canvas that used to overwrite the workflow on screen.
    if legacy:
        claims = active_client in ('', LEGACY_CLIENT) and (not active or _fresh(active, now))
    else:
        claims = focused or not active or active_client == client or not _fresh(active, now)
    if claims:
        active, active_client = record, client
    store = {'active': active, 'active_client': active_client, 'clients': clients}
    path = _file()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle, tmp = tempfile.mkstemp(prefix='.active-workflow-', suffix='.json', dir=os.path.dirname(path))
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as stream:
            json.dump(store, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return read()


def read() -> dict:
    """The canvas the user is looking at, plus any other live canvas, or ``{}`` when nobody reported."""
    store = _load()
    active = store.get('active') or {}
    if not isinstance(active, dict) or not active:
        return {}
    now = time.time()
    others = _live(store, now, str(store.get('active_client') or ''))
    record = dict(active)
    if others:
        record['others'] = others
    return record


def clear() -> None:
    with contextlib.suppress(OSError):
        os.unlink(_file())
