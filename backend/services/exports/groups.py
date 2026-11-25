"""One run, one export folder.

The export directory used to be flat: a run's files were distinguishable only by the ledger. A
group is the folder a run owns, named ``{workflow}_{YYYY-MM-DD_HH-MM-SS}``, and this module is the
ONE place that names, creates and resolves it. Download/delete/list, the writer and the AI workspace
mount all ask here, so a name can never become a path oracle in one endpoint while another is safe.

A name is always a single path segment. ``group`` and ``name`` are validated separately, then the
resolved real path must still live under ``export_dir/<group>``.
"""

from __future__ import annotations

import os
import re
import time

from core.refs import sanitize_filename

from services.exports.browser import export_entry, is_staged

MANUAL_GROUP = '_手动导出'
LEGACY_GROUP = '_历史产物'
GROUP_BYTES = 80
_STAMP = re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$')
#: A run folder is ``{workflow}_{YYYY-MM-DD_HH-MM-SS}[-N]``. The scan at the end of
#: :func:`build_tree` accepts only this shape, so an arbitrary user folder under the export root
#: (``sub/`` in the clear-all test) is not promoted to a group.
_GROUP_NAME = re.compile(r'_\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}(?:-\d+)?$')


def _cut_bytes(text: str, limit: int) -> str:
    raw = str(text or '')
    encoded = raw.encode('utf-8')
    if len(encoded) <= limit:
        return raw
    return encoded[:limit].decode('utf-8', 'ignore')


def _safe_segment(value: str, limit: int = 200) -> str:
    """One path segment capped by UTF-8 BYTES, the limit ext4/APFS enforce.

    ``sanitize_filename(..., truncate=False)`` keeps the other guards (separators, device names,
    leading dots) but not the cap; slicing the result by characters let an 80-character Chinese
    workflow name become a 260-byte folder name — writable on Windows, ``ENAMETOOLONG`` on Linux
    and macOS. The byte cut keeps the segment inside the same budget everywhere.
    """
    clean = sanitize_filename(str(value or ''), truncate=False)
    return _cut_bytes(clean, limit).strip(' .')


def group_name(workflow_name: str, started_at: str, export_dir: str, *, attempts: int = 1000) -> str:
    """A readable, collision-free folder name; the time is the run's own start, not today's clock."""
    stamp = str(started_at or '')
    when = stamp.replace('T', '_').replace(':', '-') if _STAMP.match(stamp) else time.strftime('%Y-%m-%d_%H-%M-%S')
    base = _safe_segment(workflow_name or '未命名运行', GROUP_BYTES) or '未命名运行'
    candidate = f'{base}_{when}'
    n = 1
    while os.path.exists(os.path.join(export_dir, candidate)):
        n += 1
        if n > attempts:
            raise OSError(f'cannot allocate export group under {export_dir}')
        candidate = f'{base}_{when}-{n}'
    return candidate


def resolve_group_dir(export_dir: str, group: str, *, must_exist: bool = False) -> str:
    """The resolved directory for *group*, or '' when the name is not one safe segment."""
    clean = _safe_segment(group, 200)
    if not clean or clean != str(group or '').strip() or clean in ('.', '..'):
        return ''
    root = os.path.realpath(export_dir)
    candidate = os.path.realpath(os.path.join(root, clean))
    if candidate == root or not candidate.startswith(root + os.sep):
        return ''
    if must_exist and not os.path.isdir(candidate):
        return ''
    return candidate


def ensure_group(export_dir: str, group: str) -> str:
    path = resolve_group_dir(export_dir, group)
    if not path:
        raise ValueError(f'invalid export group: {group!r}')
    os.makedirs(path, exist_ok=True)
    return path


def resolve_member(export_dir: str, group: str, name: str) -> str:
    """One file inside one group, or '' for traversal/absolute/missing."""
    directory = resolve_group_dir(export_dir, group, must_exist=True)
    if not directory:
        return ''
    clean = _safe_segment(name, 240)
    if not clean or clean != os.path.basename(str(name or '')) or clean in ('.', '..'):
        return ''
    candidate = os.path.realpath(os.path.join(directory, clean))
    if not candidate.startswith(directory + os.sep) or not os.path.isfile(candidate):
        return ''
    return candidate


def resolve_listed_member(export_dir: str, group: str, name: str) -> tuple[str, str]:
    """Resolve a listed file to ``(path, group)``; a named group is never widened.

    A caller that supplied a group is answered inside THAT group only — an unknown group is a
    refusal, not a licence to find a same-named file somewhere else. Without a group, the two
    folders whose files carry no run row are tried in order (the manual shelf, then the legacy
    flat root); the caller looks the ledger up first when it may have a run group.
    """
    named = str(group or '')
    if named == LEGACY_GROUP:
        # The legacy bucket is the flat root plus the migration folder; both are one group id.
        from services.exports.browser import resolve_export_file

        path = resolve_member(export_dir, LEGACY_GROUP, name) or resolve_export_file(export_dir, name)
        return path, (LEGACY_GROUP if path else '')
    if named:
        return resolve_member(export_dir, named, name), named
    path = resolve_member(export_dir, MANUAL_GROUP, name)
    if path:
        return path, MANUAL_GROUP
    from services.exports.browser import resolve_export_file

    path = resolve_export_file(export_dir, name)
    return path, (LEGACY_GROUP if path else '')


def _root_files(export_dir: str, limit: int = 500) -> list[dict]:
    """Legacy flat files — only the ones a migration has not moved yet.

    A staged writer file and the migration manifest are bookkeeping, never exports.
    """
    if not export_dir or not os.path.isdir(export_dir):
        return []
    rows = []
    with os.scandir(export_dir) as handles:
        for entry in handles:
            if entry.name == 'migration_manifest.json' or is_staged(entry.name):
                continue
            try:
                if not entry.is_file(follow_symlinks=False):
                    continue
                stat = entry.stat()
            except OSError:
                continue
            rows.append(export_entry(entry.name, stat.st_size, int(stat.st_mtime)))
    rows.sort(key=lambda row: (row['mtime'], row['name']), reverse=True)
    return rows[: max(1, int(limit or 500))]


def _group_row(group: str, files: list[dict], **extra) -> dict:
    return {
        'id': group,
        'label': group,
        'kind': 'run',
        'run_id': '',
        'workflow_name': '',
        'created_at': '',
        'files': files,
        **extra,
    }


def build_tree(export_dir: str, ledger: list[dict], limit: int = 500) -> list[dict]:
    """Groups for the panel, newest first. The run record is the group's identity.

    Every file on disk stays reachable from this page: a live run's folder, the manual shelf,
    the legacy flat root/migration bucket, and a folder whose run row was deleted. The scan at
    the end is deliberate — the tree is the only panel that can browse or clear such a folder,
    so a directory that no ledger row names must not become invisible.
    """
    seen: set[str] = set()
    groups: list[dict] = []
    for run in ledger or ():
        group = str(run.get('export_group') or '')
        if not group or group in seen:
            continue
        files = list_group(export_dir, group, limit)
        if not files:
            continue
        seen.add(group)
        groups.append(
            _group_row(
                group,
                files,
                run_id=str(run.get('run_id') or ''),
                workflow_name=str(run.get('workflow_name') or ''),
                created_at=str(run.get('started_at') or ''),
            )
        )
    # The legacy flat root and the migration bucket are one browsable group, whether or not a
    # run row still names it. A file with no run is exactly what ``_历史产物`` exists for.
    legacy = {row['name']: row for row in _root_files(export_dir, limit)}
    for row in list_group(export_dir, LEGACY_GROUP, limit):
        legacy.setdefault(row['name'], row)
    if legacy:
        seen.add(LEGACY_GROUP)
        groups.append(
            _group_row(
                LEGACY_GROUP,
                sorted(legacy.values(), key=lambda row: (row['mtime'], row['name']), reverse=True),
                kind='legacy',
            )
        )
    manual = list_group(export_dir, MANUAL_GROUP, limit)
    if manual:
        seen.add(MANUAL_GROUP)
        groups.append(_group_row(MANUAL_GROUP, manual, kind='manual'))
    try:
        entries = sorted(os.scandir(export_dir), key=lambda entry: entry.name)
    except OSError:
        entries = []
    for entry in entries:
        if entry.name in seen or entry.name.startswith('.') or not _GROUP_NAME.search(entry.name):
            continue
        try:
            if not entry.is_dir(follow_symlinks=False):
                continue
        except OSError:
            continue
        files = list_group(export_dir, entry.name, limit)
        if not files:
            continue
        seen.add(entry.name)
        groups.append(_group_row(entry.name, files, kind='folder'))
    return groups


def list_group(export_dir: str, group: str, limit: int = 500) -> list[dict]:
    directory = resolve_group_dir(export_dir, group, must_exist=True)
    if not directory:
        return []
    rows = []
    with os.scandir(directory) as handles:
        for entry in handles:
            if is_staged(entry.name):
                continue
            try:
                if not entry.is_file(follow_symlinks=False):
                    continue
                stat = entry.stat()
            except OSError:
                continue
            rows.append(export_entry(entry.name, stat.st_size, int(stat.st_mtime)))
    rows.sort(key=lambda row: (row['mtime'], row['name']), reverse=True)
    return rows[: max(1, int(limit or 500))]
