"""Document handles: one signed reference the viewer and the assistant may pass around.

A handle is ``base64url(payload) + '.' + base64url(hmac)``. The payload names a SOURCE and that
source's own id (an export group + file name), never an absolute path. Signing keeps a client from
editing a group name into ``..``; the source still re-resolves through the export browser's own
allowlist on every read, so a moved file is a named miss rather than a stale path.

A handle is minted per response and never stored: the database keeps ``source + id``, and a handle
that outlives a file simply resolves to ``document.notFound``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json

from core.config import Config

from services.documents import exports as _exports
from services.documents.errors import DocumentError

#: A new source is one module plus this line; its ``resolve(ref)`` owns path safety.
SOURCES = {'exports': _exports}

MAX_TEXT = 256 * 1024


def _key() -> bytes:
    return str(Config.SECRET_KEY or 'cixi-documents').encode('utf-8')


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


def mint(source: str, **ref) -> str:
    payload = {'s': str(source), **ref}
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    tag = hmac.new(_key(), raw, hashlib.sha256).digest()[:16]
    return _b64(raw) + '.' + _b64(tag)


def payload(handle: str) -> dict:
    try:
        raw_part, tag_part = str(handle or '').split('.', 1)
        raw, tag = _unb64(raw_part), _unb64(tag_part)
    except (ValueError, TypeError) as exc:
        raise DocumentError('document.badHandle', 400) from exc
    expected = hmac.new(_key(), raw, hashlib.sha256).digest()[:16]
    if not hmac.compare_digest(tag, expected):
        raise DocumentError('document.badHandle', 400)
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise DocumentError('document.badHandle', 400) from exc
    if not isinstance(data, dict) or data.get('s') not in SOURCES:
        raise DocumentError('document.badHandle', 400)
    return data


def resolve(handle: str) -> dict:
    data = payload(handle)
    return SOURCES[data['s']].resolve(data)


def text(handle: str, *, limit: int = MAX_TEXT, page: int = 1) -> dict:
    data = payload(handle)
    return SOURCES[data['s']].text(data, limit=max(1, min(int(limit or MAX_TEXT), MAX_TEXT)), page=page)
