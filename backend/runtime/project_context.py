"""The open project: which ``.cixi/`` directory a scope's canvas, runs and exports speak for.

A project is a directory the user owns — ``my-paper/.cixi/{workflows,datasets,runs,exports}`` —
so it is portable and an external agent can edit it without the app. Which one is open is a small
pointer file under the account's data root, resolved at CALL time: a test that points
``Config.DATA_DIR`` elsewhere must not inherit the previous choice, and a worker thread that
re-binds the account must see that account's project.

This module only reads and writes the pointer. The overlay it implies on a scope's data paths lives
in :mod:`runtime.paths` (``active()``), and the policy — refusing a switch while a run is live,
naming the refusal — lives in :mod:`services.projects.store`. The split keeps this file importable
from ``runtime.paths`` without a cycle and without dragging the run engine into a path lookup.

An unreadable or stale pointer (the directory moved, the drive is unplugged) answers ``None``: the
scope falls back to its account tree. That is deliberate — ``paths.active()`` is called on error
paths and at boot, where raising would turn "the project folder is gone" into a 500 on every route.
Opening a project again rewrites the pointer.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

#: The project's own directory name and manifest, declared once: ``services.projects.store`` imports
#: them from here instead of spelling ``'.cixi'`` a second time.
DIR = '.cixi'
PROJECT_FILE = 'project.json'
POINTER_FILE = 'project_root.json'


def _pointer(data_dir: str) -> Path:
    return Path(data_dir) / POINTER_FILE


def root(data_dir: str) -> Path | None:
    """The project this scope's pointer names, or ``None`` when unset/stale/not a project."""
    try:
        data = json.loads(_pointer(data_dir).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    candidate = Path(str((data or {}).get('root') or '')).expanduser()
    if not candidate.is_dir() or not (candidate / DIR / PROJECT_FILE).is_file():
        return None
    return candidate.resolve()


def set_root(data_dir: str, project_root: str | Path) -> Path:
    """Point this scope at *project_root*. The caller has already proved it is a project."""
    candidate = Path(project_root).expanduser().resolve()
    target = _pointer(data_dir)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + '.tmp')
    tmp.write_text(json.dumps({'root': str(candidate)}, ensure_ascii=False) + '\n', encoding='utf-8')
    os.replace(tmp, target)
    return candidate


def clear(data_dir: str) -> None:
    """Forget the open project (the scope returns to its account tree)."""
    _pointer(data_dir).unlink(missing_ok=True)
