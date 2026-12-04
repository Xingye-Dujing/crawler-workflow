"""A project directory: the canonical state an agent and a human both edit.

``.cixi/project.json`` names the project; ``workflows/`` holds the canvas files, ``datasets/`` the
imported tables, ``exports/`` the deliverables and ``runs/`` the durable run index. The directory is
portable: no account path is baked into it, and an external agent can read or edit it directly.

Workflow files reuse ``WorkflowManager`` (atomic replace, safe names, the canvas payload shape), so a
project file opens in the canvas exactly like an account-saved workflow. This layer adds the one thing
the canvas needs for concurrent editing: a **revision** — the SHA-256 of the file as last read — and a
write that refuses a stale revision instead of overwriting another writer.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from services.workflows.manager import WorkflowManager

PROJECT_DIR = '.cixi'
PROJECT_FILE = 'project.json'


class ProjectError(ValueError):
    """A named refusal from the project layer."""

    def __init__(self, code: str, message: str = '', *, status: int = 400):
        self.code = str(code)
        self.message = str(message or code)
        self.status = int(status)
        super().__init__(self.message)


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec='seconds')


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else ''


class Project:
    """One ``.cixi/`` directory, addressable by its root path."""

    def __init__(self, root: str | Path):
        raw = str(root or '').strip()
        if not raw:
            raise ProjectError('project.unknown', 'a project root is required', status=400)
        self.root = Path(raw).expanduser().resolve()
        self.meta_dir = self.root / PROJECT_DIR
        self.workflows_dir = self.meta_dir / 'workflows'
        self.datasets_dir = self.meta_dir / 'datasets'
        self.runs_dir = self.meta_dir / 'runs'
        self.exports_dir = self.meta_dir / 'exports'
        self._workflows: WorkflowManager | None = None

    @property
    def exists(self) -> bool:
        return (self.meta_dir / PROJECT_FILE).is_file()

    @property
    def meta_path(self) -> Path:
        return self.meta_dir / PROJECT_FILE

    def meta(self) -> dict:
        if not self.exists:
            raise ProjectError('project.unknown', f'no project at {self.root}', status=404)
        try:
            data = json.loads(self.meta_path.read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            raise ProjectError('project.invalid', f'unreadable project file: {exc}', status=400) from exc
        return data if isinstance(data, dict) else {}

    def init(self, name: str = '') -> dict:
        """Create the directory once; a second init with the same name is a no-op."""
        self.meta_dir.mkdir(parents=True, exist_ok=True)
        for directory in (self.workflows_dir, self.datasets_dir, self.runs_dir, self.exports_dir):
            directory.mkdir(parents=True, exist_ok=True)
        if self.exists:
            meta = self.meta()
            if name and name != meta.get('name'):
                raise ProjectError(
                    'project.exists',
                    f'{self.root} already holds project {meta.get("name")!r}',
                    status=409,
                )
            return meta
        meta = {'name': str(name or self.root.name or 'project'), 'version': 1, 'created_at': _now()}
        self._write_json(self.meta_path, meta)
        return meta

    def _write_json(self, path: Path, payload: dict) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + '.tmp')
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        tmp.replace(path)

    def workflows(self) -> WorkflowManager:
        if self._workflows is None:
            if not self.exists:
                raise ProjectError('project.unknown', f'no project at {self.root}', status=404)
            self._workflows = WorkflowManager(str(self.workflows_dir))
        return self._workflows

    def workflow_list(self) -> list[dict]:
        store = self.workflows()
        rows = []
        for name in store.list_workflows():
            path = Path(store.path_for(name))
            rows.append({'name': name, 'revision': _digest(path)})
        return rows

    def workflow_read(self, name: str) -> dict:
        store = self.workflows()
        payload = store.load(str(name or ''))
        if payload is None:
            raise ProjectError('workflow.unknown', f'no workflow {name!r} in {self.root}', status=404)
        return {'workflow': payload, 'revision': _digest(Path(store.path_for(name)))}

    def workflow_write(self, name: str, workflow: dict, expected_revision: str = '') -> dict:
        if not isinstance(workflow, dict):
            raise ProjectError('workflow.invalid', 'workflow must be a JSON object')
        store = self.workflows()
        path = Path(store.path_for(str(name or '')))
        current = _digest(path)
        if str(expected_revision or '') != current:
            raise ProjectError(
                'workflow.revision_conflict',
                f'{name!r} changed since it was read; reload and retry',
                status=409,
            )
        store.save(str(name or ''), workflow)
        return {'name': store.clean_name(name), 'revision': _digest(path)}

    def workflow_preview(self, name: str, expected_revision: str = '') -> dict:
        """Answer what a write would replace, without writing it (the operation's dry run)."""
        store = self.workflows()
        path = Path(store.path_for(str(name or '')))
        current = _digest(path)
        if str(expected_revision or '') != current:
            raise ProjectError(
                'workflow.revision_conflict',
                f'{name!r} changed since it was read; reload and retry',
                status=409,
            )
        return {'name': store.clean_name(name), 'revision': current, 'would_write': True}

    def status(self) -> dict:
        meta = self.meta()
        return {
            'ok': True,
            'root': str(self.root),
            'name': str(meta.get('name') or ''),
            'workflows': len(self.workflows().list_workflows()),
            'datasets': len(list(self.datasets_dir.glob('*'))) if self.datasets_dir.is_dir() else 0,
            'runs': len(list(self.runs_dir.glob('*'))) if self.runs_dir.is_dir() else 0,
            'exports': len(list(self.exports_dir.glob('*'))) if self.exports_dir.is_dir() else 0,
        }
