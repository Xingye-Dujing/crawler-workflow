"""The viewer's byte door: one signed handle in, a file (or a refusal) out.

The handle carries no path. It names an export group and file name, and the export browser's own
resolver re-checks both on every request. ``send_file(conditional=True)`` supplies Range and ETag,
which is what a PDF reader needs to page a large file.
"""

from __future__ import annotations

from flask import Blueprint, jsonify, request, send_file

from services import documents
from services.documents.errors import DocumentError

bp = Blueprint('documents', __name__, url_prefix='/api/documents')


def _refusal(exc: DocumentError):
    return jsonify({'ok': False, 'error': exc.code, 'key': exc.code}), exc.status


@bp.get('/<handle>')
def content(handle):
    try:
        entry = documents.resolve(handle)
    except DocumentError as exc:
        return _refusal(exc)
    return send_file(
        entry['path'],
        mimetype=entry['mime'],
        as_attachment=not entry['viewable'],
        download_name=entry['name'],
        conditional=True,
        max_age=0,
    )


@bp.get('/<handle>/meta')
def meta(handle):
    try:
        entry = documents.resolve(handle)
    except DocumentError as exc:
        return _refusal(exc)
    return jsonify(
        {
            'ok': True,
            'handle': handle,
            'name': entry['name'],
            'group': entry['group'],
            'mime': entry['mime'],
            'kind': entry['kind'],
            'viewable': entry['viewable'],
            'size': entry['size'],
        }
    )


@bp.get('/<handle>/text')
def text(handle):
    """A bounded extraction for the viewer: raw text for text files, pages for a PDF.

    The viewer never downloads a whole table to render it; this route is the same reader the
    assistant's ``document_read`` uses, capped by the service.
    """
    try:
        limit = int(request.args.get('limit') or documents.MAX_TEXT)
    except (TypeError, ValueError):
        limit = documents.MAX_TEXT
    try:
        page = int(request.args.get('page') or 1)
    except (TypeError, ValueError):
        page = 1
    try:
        return jsonify({'ok': True, **documents.text(handle, limit=limit, page=page)})
    except DocumentError as exc:
        return _refusal(exc)
