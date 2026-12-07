"""The viewer's reads for the assistant: one handle, its metadata and bounded text.

A handle is what ``export_list`` hands back; these tools never take a path and never read the whole
file. A PDF is read page by page (``next_page`` says where to continue), and every answer says
``truncated`` rather than pretending the tail does not exist.
"""

from __future__ import annotations

from ai.errors import AIError
from ai.types import ToolSpec
from services import documents
from services.documents.errors import DocumentError


def _refused(exc: DocumentError) -> AIError:
    detail = f'{exc.code}: {exc.params.get("name", "")}'.strip()
    return AIError('ai.toolRefused', kind='bad_request', tool='document', reason=detail)


def tool_document_meta(args: dict, _ctx: dict) -> dict:
    handle = str(args.get('handle') or '').strip()
    if not handle:
        raise AIError('ai.toolRefused', kind='bad_request', tool='document_meta', reason='handle is missing')
    try:
        entry = documents.resolve(handle)
    except DocumentError as exc:
        raise _refused(exc) from exc
    return {key: entry[key] for key in ('name', 'group', 'mime', 'kind', 'viewable', 'size')}


def tool_document_read(args: dict, _ctx: dict) -> dict:
    handle = str(args.get('handle') or '').strip()
    if not handle:
        raise AIError('ai.toolRefused', kind='bad_request', tool='document_read', reason='handle is missing')
    try:
        page = max(1, int(args.get('page') or 1))
    except (TypeError, ValueError) as exc:
        raise AIError(
            'ai.toolRefused', kind='bad_request', tool='document_read', reason='page is not a number'
        ) from exc
    try:
        limit = int(args.get('limit') or documents.MAX_TEXT)
    except (TypeError, ValueError):
        limit = documents.MAX_TEXT
    try:
        return documents.text(handle, limit=limit, page=page)
    except DocumentError as exc:
        raise _refused(exc) from exc


TOOLS = (
    ToolSpec(
        'document_meta',
        'Read one document handle’s name, kind, MIME type and size before reading its text.',
        {
            'type': 'object',
            'properties': {'handle': {'type': 'string', 'description': 'A handle from export_list.'}},
            'required': ['handle'],
        },
        handler=tool_document_meta,
        permission='read:project',
    ),
    ToolSpec(
        'document_read',
        'Read a bounded text extraction of one document: raw text for CSV/MD/TXT/JSON, page by page '
        'for a PDF. The answer says truncated and, for a PDF, next_page.',
        {
            'type': 'object',
            'properties': {
                'handle': {'type': 'string'},
                'page': {'type': 'integer', 'description': 'First PDF page, 1-based.'},
                'limit': {'type': 'integer', 'description': 'Character cap; the server applies its own ceiling.'},
            },
            'required': ['handle'],
        },
        handler=tool_document_read,
        permission='read:project',
    ),
)
