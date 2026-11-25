"""Reading side of ``EXPORT_DIR``: list, download, delete.

Exports have always been write-only — a run produced files under
``data/exports`` and the only way to find them was to open a file manager. That
is a strange shape for a tool whose whole output IS files, so this is the reader:
a bounded listing the panel can sort, a download that can only name a file that
is really there, and a delete that can only remove one file at a time.

Path safety is the point of doing this in one place rather than three
endpoints. Every entry point takes a *name*, never a path, and resolves it
through :func:`resolve_export_file`, which rejects separators, traversal and
anything that lands outside the export directory after resolution. A browser
that sends ``..\\..\\config.py`` gets a 404, not the repository's source.

Nothing here deletes on a clock (that is housekeeping's job) and nothing here
walks subdirectories: exports are flat by construction, and a recursive delete
is the kind of convenience that eventually removes something the user meant to
keep.
"""

import logging
import os
import re

from core.refs import sanitize_filename

from i18n import t

logger = logging.getLogger(__name__)

#: A file a writer is still producing: ``save`` stages ``<stem>.<hex>.part<ext>`` beside the target
#: and renames it in one step. The staged name used to keep the REAL extension, so the panel listed
#: a half-written ``.csv`` — sortable, downloadable, and indistinguishable from a finished export.
#: It stays out of the listing and out of every download that goes through this module.
_STAGED = re.compile(r'\.part(?:\.[A-Za-z0-9]+)?$', re.IGNORECASE)


def is_staged(name: str) -> bool:
    """Whether *name* is a writer's not-yet-renamed temp file."""
    return bool(_STAGED.search(str(name or '')))


#: Refused extensions. The panel can show the file but must not hand back a
#: script or an executable with a content type that a browser might act on.
#: SVG and XML join the list because both can carry script/entity payloads and a browser
#: renders them from this app's own origin; a whitelist would be better, but every format the
#: writers produce must stay downloadable. ``resolve_export_file`` already refuses traversal.
UNSAFE_DOWNLOADS = ('.py', '.js', '.html', '.htm', '.exe', '.bat', '.cmd', '.sh', '.dll', '.svg', '.xml')

#: A listing this long stops being useful and starts being a memory problem;
#: the caller pages by narrowing the prefix instead.
MAX_ENTRIES = 500

#: Recognised kinds, so the panel can label a row without parsing the name.
KINDS = {
    '.csv': 'csv',
    '.json': 'json',
    '.xlsx': 'excel',
    '.xls': 'excel',
    '.txt': 'text',
    '.md': 'markdown',
    '.png': 'image',
    '.pdf': 'pdf',
    '.html': 'report',
    '.htm': 'report',
}

#: The report writer's own prefix. A name outside it is not a report, whatever
#: its extension claims — see :func:`resolve_report_path`.
REPORT_PREFIX = 'report-'


def resolve_report_path(export_dir: str, name: str) -> str:
    """One generated report's resolved path, or '' when it is not one.

    ``.html`` is on the refused-to-download list on purpose: a file the browser
    renders in this app's origin can read this app's pages. A report is still
    worth showing, so it gets its own door instead of the general one — only a
    name this product's own writer produces resolves, and the route that serves
    it sends a Content-Security-Policy that forbids script. Anything else — a
    stray page dropped into the folder, another user's file — answers as it would
    for a path outside the directory: nothing found.
    """
    cleaned = sanitize_filename(name, truncate=False)
    if not cleaned.startswith(REPORT_PREFIX):
        return ''
    if os.path.splitext(cleaned)[1].lower() not in ('.html', '.htm'):
        return ''
    path = resolve_export_file(export_dir, cleaned)
    return path if os.path.splitext(path)[1].lower() in ('.html', '.htm') else ''


def export_entry(name: str, size: int, mtime: int) -> dict:
    """One listed export file: the ONE shape every listing serves (flat list and grouped tree).

    ``kind`` labels the row and decides whether the panel offers a report's 查看 door; the
    ``downloadable`` flag is the SAME rule :func:`resolve_download_path` enforces. A second
    listing that omitted them offered a download button for a file the server refuses and
    hid the report viewer, so both listings now share this builder.
    """
    extension = os.path.splitext(str(name or ''))[1].lower()
    return {
        'name': str(name or ''),
        'size': int(size or 0),
        'mtime': int(mtime or 0),
        'kind': KINDS.get(extension, 'other'),
        'downloadable': extension not in UNSAFE_DOWNLOADS,
    }


def list_exports(export_dir: str, limit: int = MAX_ENTRIES, offset: int = 0) -> list:
    """Every file in *export_dir*, newest first, with size and mtime.

    ``offset`` pages past a prefix the caller could not act on (a bulk clear whose first page
    is entirely pinned): the listing is capped, so a single scan could stop behind a locked head
    and report the folder as cleared while deletable files sat past it.

    Unreadable entries are skipped rather than failing the listing: one file
    locked by Excel must not empty the panel.
    """
    if not export_dir or not os.path.isdir(export_dir):
        return []
    entries = []
    with os.scandir(export_dir) as handles:
        for entry in handles:
            if is_staged(entry.name):
                # A writer's temp file is not an export yet (see ``_STAGED``).
                continue
            try:
                if not entry.is_file(follow_symlinks=False):
                    continue
                stat = entry.stat()
            except OSError:
                continue
            entries.append(export_entry(entry.name, stat.st_size, int(stat.st_mtime)))
    entries.sort(key=lambda row: (row['mtime'], row['name']), reverse=True)
    start = max(0, int(offset or 0))
    return entries[start : start + max(1, min(int(limit or MAX_ENTRIES), MAX_ENTRIES))]


def resolve_export_file(export_dir: str, name: str) -> str:
    """The absolute path of export file *name*, or '' when it is not one.

    Three separate reasons a name can be bad and they all answer the same way:
    empty. A caller that distinguishes "not found" from "not allowed" would be
    handing out a directory oracle, so both cases return '' and the endpoints
    both answer 404.
    """
    # ``truncate=False``: the real file may be longer than the write cap (a suffix is
    # appended after the stem is capped), so capping here would make a present file
    # unresolvable. Separators/traversal are still stripped; containment is checked below.
    cleaned = sanitize_filename(name, truncate=False)
    if not cleaned or not export_dir or is_staged(cleaned):
        # A staged temp file is never addressable: it is a write in progress, not an export.
        return ''
    root = os.path.realpath(export_dir)
    candidate = os.path.realpath(os.path.join(root, cleaned))
    if candidate == root or not candidate.startswith(root + os.sep):
        return ''
    if not os.path.isfile(candidate):
        return ''
    return candidate


def is_downloadable(path: str) -> bool:
    """Whether a resolved export path may be handed to a browser."""
    return os.path.splitext(path)[1].lower() not in UNSAFE_DOWNLOADS


def resolve_download_path(export_dir: str, name: str) -> str:
    """Like :func:`resolve_export_file`, and additionally refuses the kinds the
    listing already marks ``downloadable: False``.

    The flag has to be enforced here rather than trusted from the panel: a
    listing that says "not downloadable" while ``?name=`` still returns the file
    is a rule that only exists in the UI, and the UI is the part an attacker
    edits. Deletion keeps using :func:`resolve_export_file` — removing a stray
    script from the export folder is legitimate, serving it is not.
    """
    path = resolve_export_file(export_dir, name)
    if not path or not is_downloadable(path):
        return ''
    return path


def delete_export_file(export_dir: str, name: str) -> bool:
    """Remove ONE export file. True when it is gone afterwards.

    A missing file is not an error to report as success-with-nothing: the caller
    asked for a state, and after this returns the state holds.
    """
    path = resolve_export_file(export_dir, name)
    if not path:
        return False
    try:
        os.remove(path)
    except OSError as e:
        logger.warning(t('misc.exportDeleteFailed', name=name, err=e))
        return not os.path.exists(path)
    return not os.path.exists(path)


#: One batched part file's shape, as ``PartWriter`` names them: ``{stem}.part{NNN}{ext}``.
#: The greedy stem and the mandatory ``.part<digits>`` keep a merged ``{stem}{ext}`` or a live
#: ``{stem}.live{ext}`` from ever matching — only a shard does.
_PART_NAME = re.compile(r'^(?P<stem>.+)\.part(?P<n>\d+)\.(?P<ext>[A-Za-z0-9]+)$')


def part_batch_names(export_dir: str, name: str):
    """Every shard filename in *export_dir* that belongs to the SAME batch as *name*.

    ``name`` is one clicked part file; the batch is all files sharing its stem and extension and
    matching ``{stem}.part{NNN}{ext}`` — i.e. exactly the shards ``PartWriter`` flushed for that
    one output. Returns ``None`` when *name* is not a shard at all (a merged file, another kind),
    so the caller refuses rather than deleting nothing quietly. The merged file, other stems and
    other extensions are NEVER included; matching reads the same directory listing the panel shows,
    so a name here is always a real file inside the export folder.
    """
    clicked = _PART_NAME.match(sanitize_filename(name, truncate=False))
    if not clicked:
        return None
    stem, ext = clicked.group('stem'), clicked.group('ext').lower()
    batch = []
    for row in list_exports(export_dir):
        match = _PART_NAME.match(row['name'])
        if match and match.group('stem') == stem and match.group('ext').lower() == ext:
            batch.append(row['name'])
    return batch


def export_usage(export_dir: str) -> dict:
    """Totals for the panel header, over EVERY file, not the paged listing.

    ``list_exports`` caps itself at ``MAX_ENTRIES`` for the table; summing that answer reported
    "500 files / X MB" forever once the archive grew past the cap. Walk the directory instead.
    """
    files = 0
    size = 0
    if export_dir and os.path.isdir(export_dir):
        for root, _dirs, names in os.walk(export_dir):
            for name in names:
                if is_staged(name):
                    continue
                try:
                    stat = os.stat(os.path.join(root, name))
                except OSError:
                    continue
                files += 1
                size += int(stat.st_size or 0)
    return {'files': files, 'bytes': size}
