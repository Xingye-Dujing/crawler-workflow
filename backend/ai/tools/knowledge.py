"""The user's knowledge base: list, search, read, write, import a produced file, delete.

Entries are the person's own notes. The assistant writes one only when it was asked to keep
something, and it deletes one only on an explicit request (the delete operation needs approval on
every external surface).
"""

from __future__ import annotations

import csv
import io
from collections.abc import Callable

from ai.errors import AIError
from ai.types import ToolSpec
from services import documents
from services import knowledge as store
from services.documents.errors import DocumentError
from services.knowledge import KnowledgeError

CSV_ROWS = 20


def _refused(exc: KnowledgeError) -> AIError:
    return AIError(exc.key, kind='bad_request', **exc.params)


def _call(tool: str, work: Callable):
    """Run one store call, turning its named refusal (or a bad argument) into an AI error."""
    try:
        return work()
    except KnowledgeError as exc:
        raise _refused(exc) from exc
    except (TypeError, ValueError) as exc:
        raise AIError('ai.toolRefused', kind='bad_request', tool=tool, reason=str(exc)[:160]) from exc


def _clean_project(value) -> str:
    return str(value or '').strip() or store.project_tag()


def tool_knowledge_list(args: dict, _ctx: dict) -> dict:
    rows = _call(
        'knowledge_list',
        lambda: store.listing(
            collection_id=str(args.get('collection_id') or ''),
            project=_clean_project(args.get('project')),
            limit=int(args.get('limit') or 50),
        ),
    )
    return {'collections': store.collections(), 'entries': rows, 'count': len(rows)}


def tool_knowledge_search(args: dict, _ctx: dict) -> dict:
    query = str(args.get('query') or '')
    rows = _call(
        'knowledge_search',
        lambda: store.search(
            query,
            collection_id=str(args.get('collection_id') or ''),
            project=_clean_project(args.get('project')),
            limit=int(args.get('limit') or 20),
        ),
    )
    return {'query': query, 'results': rows, 'count': len(rows)}


def tool_knowledge_read(args: dict, _ctx: dict) -> dict:
    return _call('knowledge_read', lambda: store.read(str(args.get('entry_id') or '')))


def tool_knowledge_write(args: dict, _ctx: dict) -> dict:
    return _call(
        'knowledge_write',
        lambda: store.write(
            entry_id=str(args.get('entry_id') or ''),
            title=str(args.get('title') or ''),
            body_md=str(args.get('body_md') or ''),
            collection_id=str(args.get('collection_id') or store.INBOX),
            tags=str(args.get('tags') or ''),
            project=_clean_project(args.get('project')),
            source_kind=str(args.get('source_kind') or ''),
            source_id=str(args.get('source_id') or ''),
            links=[dict(item) for item in args.get('links') or () if isinstance(item, dict)],
        ),
    )


def _csv_summary(text: str) -> str:
    """Header + a few rows + the count, not the whole table (an entry is a note, not a dataset)."""
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return text
    head, body = rows[0], rows[1:]
    lines = ['| ' + ' | '.join(head) + ' |', '|' + '|'.join('---' for _ in head) + '|']
    for row in body[:CSV_ROWS]:
        lines.append('| ' + ' | '.join(row) + ' |')
    lines.append('')
    lines.append(f'({len(body)} rows; the first {min(len(body), CSV_ROWS)} are shown)')
    return '\n'.join(lines)


def _pdf_body(handle: str) -> tuple[str, bool]:
    """Read a PDF page by page until the entry cap; the last answer says whether it was cut."""
    chunks: list[str] = []
    page = 1
    used = 0
    truncated = False
    while used < store.MAX_BODY:
        answer = documents.text(handle, limit=store.MAX_BODY - used, page=page)
        chunks.append(answer['text'])
        used += len(answer['text'])
        truncated = bool(answer.get('truncated'))
        next_page = int(answer.get('next_page') or 0)
        if not next_page:
            break
        page = next_page
    return '\n\n'.join(chunks)[: store.MAX_BODY], truncated


def tool_knowledge_import(args: dict, _ctx: dict) -> dict:
    """Turn one produced file into an entry: text as-is, a PDF page by page, a CSV as a summary."""
    handle = str(args.get('handle') or '').strip()
    if not handle:
        raise AIError('ai.toolRefused', kind='bad_request', tool='knowledge_import', reason='handle is missing')
    try:
        meta = documents.resolve(handle)
        if meta['kind'] == 'pdf':
            body, truncated = _pdf_body(handle)
        else:
            answer = documents.text(handle, limit=store.MAX_BODY)
            body, truncated = answer['text'], bool(answer.get('truncated'))
            if meta['kind'] == 'csv':
                body = _csv_summary(body)
    except DocumentError as exc:
        raise AIError('ai.toolRefused', kind='bad_request', tool='knowledge_import', reason=exc.code) from exc
    source = f'{meta["group"]}/{meta["name"]}'
    entry = _call(
        'knowledge_import',
        lambda: store.write(
            title=str(args.get('title') or meta['name']),
            body_md=body,
            collection_id=str(args.get('collection_id') or store.INBOX),
            tags=str(args.get('tags') or ''),
            project=_clean_project(args.get('project')),
            source_kind='exports',
            source_id=source,
        ),
    )
    store.attach(entry['id'], 'exports', source, meta['name'], meta['size'])
    return {
        'entry_id': entry['id'],
        'title': entry['title'],
        'chars': len(body),
        'truncated': truncated,
        'source': source,
    }


def tool_knowledge_delete(args: dict, ctx: dict) -> dict:
    from ai.tools.shared import audit_tool

    entry_id = str(args.get('entry_id') or '').strip()
    if not entry_id:
        raise AIError('ai.toolRefused', kind='bad_request', tool='knowledge_delete', reason='entry_id is missing')
    if not store.delete(entry_id):
        raise AIError('knowledge.unknown', kind='not_found', id=entry_id)
    audit_tool('knowledge_delete', entry_id, ctx or {})
    return {'ok': True, 'deleted': entry_id}


_ENTRY_ID = {'type': 'string', 'description': 'The entry id from knowledge_list or knowledge_search.'}

TOOLS = (
    ToolSpec(
        'knowledge_list',
        'List the user’s knowledge collections and their recent entries (no bodies).',
        {
            'type': 'object',
            'properties': {
                'collection_id': {'type': 'string'},
                'project': {'type': 'string'},
                'limit': {'type': 'integer'},
            },
        },
        handler=tool_knowledge_list,
        permission='read:knowledge',
    ),
    ToolSpec(
        'knowledge_search',
        'Full-text search the user’s knowledge base; each hit carries a snippet.',
        {
            'type': 'object',
            'properties': {
                'query': {'type': 'string'},
                'collection_id': {'type': 'string'},
                'project': {'type': 'string'},
                'limit': {'type': 'integer'},
            },
            'required': ['query'],
        },
        handler=tool_knowledge_search,
        permission='read:knowledge',
    ),
    ToolSpec(
        'knowledge_read',
        'Read one knowledge entry in full, with its links and attachments.',
        {'type': 'object', 'properties': {'entry_id': _ENTRY_ID}, 'required': ['entry_id']},
        handler=tool_knowledge_read,
        permission='read:knowledge',
    ),
    ToolSpec(
        'knowledge_write',
        'Save one note/excerpt/annotation to the knowledge base (update when entry_id is given). '
        'One entry is one idea; keep the source in source_kind/source_id or links.',
        {
            'type': 'object',
            'properties': {
                'entry_id': {'type': 'string'},
                'title': {'type': 'string'},
                'body_md': {'type': 'string'},
                'collection_id': {'type': 'string'},
                'tags': {'type': 'string'},
                'source_kind': {'type': 'string'},
                'source_id': {'type': 'string'},
                'links': {'type': 'array', 'items': {'type': 'object'}},
            },
            'required': ['title'],
        },
        handler=tool_knowledge_write,
        permission='write:knowledge',
    ),
    ToolSpec(
        'knowledge_import',
        'Import one produced file into the knowledge base by its document handle: text as-is, a '
        'PDF page by page, a CSV as a header summary. The answer says when it was truncated.',
        {
            'type': 'object',
            'properties': {
                'handle': {'type': 'string'},
                'title': {'type': 'string'},
                'collection_id': {'type': 'string'},
                'tags': {'type': 'string'},
                'project': {'type': 'string'},
            },
            'required': ['handle'],
        },
        handler=tool_knowledge_import,
        permission='write:knowledge',
    ),
    ToolSpec(
        'knowledge_delete',
        'Delete one knowledge entry permanently. Only when the user asked for this exact entry.',
        {'type': 'object', 'properties': {'entry_id': _ENTRY_ID}, 'required': ['entry_id']},
        handler=tool_knowledge_delete,
        permission='write:knowledge',
    ),
)
