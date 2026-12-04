"""The active project: which ``.cixi/`` directory the canvas and runs currently speak for.

Single-user, local-first. The choice is a small file under the account's data root, resolved at CALL
time, so a test that points ``Config.DATA_DIR`` somewhere else does not inherit the previous choice.
The canvas needs no new route: ``WorkflowManager`` resolves its directory through this module, so the
existing save/load/list/run paths follow the open project.
"""

from __future__ import annotations

import json
from pathlib import Path

from runtime import paths

FILE = 'project_root.json'


def _file() -> Path:
    return Path(paths.active().data_dir) / FILE


def root() -> Path | None:
    """The active project root, or ``None`` when it is unset or no longer a project."""
    path = _file()
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    candidate = Path(str((data or {}).get('root') or '')).expanduser()
    if not candidate.is_dir() or not (candidate / '.cixi' / 'project.json').is_file():
        return None
    return candidate.resolve()


def set_root(root_path: str | Path) -> Path:
    candidate = Path(root_path).expanduser().resolve()
    if not (candidate / '.cixi' / 'project.json').is_file():
        raise ValueError(f'{candidate} is not a project (run `cixi project init` first)')
    target = _file()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps({'root': str(candidate)}, ensure_ascii=False) + '\n', encoding='utf-8')
    return candidate


def clear() -> None:
    _file().unlink(missing_ok=True)


def workflow_dir() -> str:
    active = root()
    return str(active / '.cixi' / 'workflows') if active else paths.active().workflow_dir
