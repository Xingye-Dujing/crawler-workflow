"""The user's own knowledge base (notes, excerpts, annotations) in one account-level database."""

from services.knowledge.store import (
    INBOX,
    MAX_BODY,
    MAX_ENTRIES,
    MAX_RESULTS,
    MAX_TITLE,
    KnowledgeError,
    attach,
    collections,
    create_collection,
    db_path,
    delete,
    listing,
    project_tag,
    read,
    search,
    write,
)

__all__ = [
    'INBOX',
    'MAX_BODY',
    'MAX_ENTRIES',
    'MAX_RESULTS',
    'MAX_TITLE',
    'KnowledgeError',
    'attach',
    'collections',
    'create_collection',
    'db_path',
    'delete',
    'listing',
    'project_tag',
    'read',
    'search',
    'write',
]
