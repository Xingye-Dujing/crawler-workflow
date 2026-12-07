"""The export file as a document: one resolved path and a bounded text extraction.

The export browser already owns path safety (``resolve_listed_member``); this module adds only what
a viewer needs: the MIME/kind words and a text reader the assistant may call.
"""

from __future__ import annotations

import os

from services.documents.errors import DocumentError

MIMES = {
    '.csv': 'text/csv; charset=utf-8',
    '.md': 'text/markdown; charset=utf-8',
    '.txt': 'text/plain; charset=utf-8',
    '.json': 'application/json; charset=utf-8',
    '.pdf': 'application/pdf',
    '.png': 'image/png',
    '.jpg': 'image/jpeg',
    '.jpeg': 'image/jpeg',
    '.webp': 'image/webp',
    '.xlsx': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    '.xls': 'application/vnd.ms-excel',
    '.html': 'text/html; charset=utf-8',
    '.htm': 'text/html; charset=utf-8',
}
#: What the island can draw inline. Everything else is a download, never an inline browser render
#: (an HTML file on this origin could read the app's own pages).
VIEWABLE = frozenset({'.csv', '.md', '.txt', '.json', '.pdf', '.png', '.jpg', '.jpeg', '.webp'})
KINDS = {
    '.csv': 'csv',
    '.md': 'markdown',
    '.txt': 'text',
    '.json': 'json',
    '.pdf': 'pdf',
    '.png': 'image',
    '.jpg': 'image',
    '.jpeg': 'image',
    '.webp': 'image',
    '.xlsx': 'excel',
    '.xls': 'excel',
    '.html': 'report',
    '.htm': 'report',
}
TEXT_KINDS = frozenset({'csv', 'markdown', 'text', 'json'})


def resolve(ref: dict) -> dict:
    from runtime import paths

    from services.exports.groups import resolve_listed_member

    group = str(ref.get('g') or '')
    name = str(ref.get('n') or '')
    path, resolved = resolve_listed_member(paths.active().export_dir, group, name)
    if not path or not os.path.isfile(path):
        raise DocumentError('document.notFound', 404, name=name)
    suffix = os.path.splitext(path)[1].lower()
    return {
        'path': path,
        'name': os.path.basename(path),
        'group': resolved,
        'mime': MIMES.get(suffix, 'application/octet-stream'),
        'viewable': suffix in VIEWABLE,
        'kind': KINDS.get(suffix, 'file'),
        'size': os.path.getsize(path),
    }


def text(ref: dict, *, limit: int = 256 * 1024, page: int = 1) -> dict:
    """A bounded text answer: raw text for text files, extracted pages for a PDF."""
    entry = resolve(ref)
    if entry['kind'] in TEXT_KINDS:
        with open(entry['path'], 'rb') as handle:
            raw = handle.read(limit + 1)
        return {
            'name': entry['name'],
            'kind': entry['kind'],
            'text': raw[:limit].decode('utf-8', 'replace'),
            'truncated': len(raw) > limit,
        }
    if entry['kind'] == 'pdf':
        return _pdf_text(entry, limit=limit, page=max(1, int(page or 1)))
    raise DocumentError('document.notText', 400, name=entry['name'], kind=entry['kind'])


def _pdf_text(entry: dict, *, limit: int, page: int) -> dict:
    from pypdf import PdfReader

    try:
        reader = PdfReader(entry['path'])
    except Exception as exc:  # pypdf raises its own types per version; one named refusal is enough
        raise DocumentError('document.pdfUnreadable', 400, name=entry['name'], detail=str(exc)[:160]) from exc
    total = len(reader.pages)
    if page > total:
        raise DocumentError('document.pageOutOfRange', 400, page=page, pages=total)
    pieces: list[str] = []
    used = 0
    current = page
    while current <= total and used < limit:
        try:
            page_text = reader.pages[current - 1].extract_text() or ''
        except Exception:
            page_text = ''
        pieces.append(f'[page {current}]\n{page_text}')
        used += len(page_text)
        current += 1
    body = '\n\n'.join(pieces)[:limit]
    return {
        'name': entry['name'],
        'kind': 'pdf',
        'text': body,
        'page': page,
        'pages': total,
        'next_page': current if current <= total else 0,
        'truncated': used > limit or current <= total,
    }
