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

import contextlib
import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from runtime import project_context

from services.workflows.manager import WorkflowManager

PROJECT_DIR = project_context.DIR
PROJECT_FILE = project_context.PROJECT_FILE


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

    def init(self, name: str = '', allowed_groups=None) -> dict:
        """Create the directory once; a second init with the same name is a no-op.

        ``allowed_groups`` writes the project's agent boundary at creation: the operation groups an
        EXTERNAL host may use (``mcp``/``http``). The owner's own shell and panel are never limited —
        a boundary is a promise the project makes to a host, not a lock on its author. Empty means
        unrestricted, which is what every project created before this field existed is.
        """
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
        groups = [str(group).strip() for group in (allowed_groups or []) if str(group).strip()]
        if groups:
            meta['agents'] = {'allowed_groups': groups}
        self._write_json(self.meta_path, meta)
        return meta

    def set_policy(self, allowed_groups) -> dict:
        """Replace the agent boundary. An empty list removes it (the project is unrestricted again)."""
        meta = self.meta()
        groups = [str(group).strip() for group in (allowed_groups or []) if str(group).strip()]
        if groups:
            meta['agents'] = {'allowed_groups': groups}
        else:
            meta.pop('agents', None)
        self._write_json(self.meta_path, meta)
        return self.policy()

    def policy(self) -> dict:
        """The agent boundary this project declares, as ``{'allowed_groups': (...)}``.

        Absent or empty means unrestricted. A field of the wrong shape is refused by name: guessing
        would either widen a boundary the author meant to close or close one they left open.
        """
        agents = self.meta().get('agents')
        if agents is None:
            return {'allowed_groups': ()}
        if not isinstance(agents, dict):
            raise ProjectError('project.invalid', 'agents must be a JSON object', status=400)
        groups = agents.get('allowed_groups')
        if groups is None:
            return {'allowed_groups': ()}
        if not isinstance(groups, list) or any(not isinstance(group, str) for group in groups):
            raise ProjectError('project.invalid', 'agents.allowed_groups must be a list of strings', status=400)
        return {'allowed_groups': tuple(str(group).strip() for group in groups if str(group).strip())}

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
            'datasets': _count_rows(self.datasets_dir / 'datasets.db', 'datasets'),
            'runs': _count_rows(self.runs_dir / 'runs.db', 'runs'),
            'exports': _count_files(self.exports_dir),
        }


def _count_files(directory: Path) -> int:
    """Files under *directory*, groups included — a chart lives in ``<group>/<name>.png``."""
    if not directory.is_dir():
        return 0
    return sum(1 for path in directory.rglob('*') if path.is_file())


#: The two project indexes whose size `status` reports. A mapping, not an f-string: no table name
#: from outside ever reaches SQL.
_COUNT_SQL = {'runs': 'SELECT COUNT(*) FROM runs', 'datasets': 'SELECT COUNT(*) FROM datasets'}


def _count_rows(ledger: Path, table: str) -> int | None:
    """Rows in one of a project's own SQLite indexes, or ``None`` when it exists but is unreadable.

    ``None`` is not ``0``: an unreadable ledger is a fact the caller must not round down to
    "this project never ran/had anything". A missing file IS zero — nothing has been written yet.
    """
    if not ledger.is_file():
        return 0
    sql = _COUNT_SQL.get(table)
    if sql is None:
        raise ValueError(f'no count query for {table!r}')
    try:
        # ``closing``, not ``with connect(...)``: the connection's own context manager commits a
        # transaction, it does not close the handle (which on Windows keeps the file locked).
        with contextlib.closing(sqlite3.connect(ledger, timeout=2)) as conn:
            return int(conn.execute(sql).fetchone()[0])
    except sqlite3.Error:
        return None


def active_project() -> Project | None:
    """The project this scope has open, or ``None`` when it has none."""
    from runtime import paths

    opened = project_context.root(paths.scope().data_dir)
    return Project(opened) if opened is not None else None


def active_root() -> str:
    """The open project's root as a STRING tag (``''`` when none) — the scope a new conversation or a
    listing belongs to. Light on purpose: the AI store, the engine's projector and the panel all ask
    this per call, and none of them needs a ``Project`` object to answer."""
    project = active_project()
    return str(project.root) if project is not None else ''


#: Callers that are NOT the machine's owner: a host (or an HTTP client) holding the project's
#: operations. The CLI and the panel are the owner's own hands and are never limited by a boundary.
EXTERNAL_CALLERS = frozenset({'mcp', 'http'})

#: The verbs that choose WHICH project is open or what it allows. A host under a boundary may not
#: call them: it could step into an unrestricted project (or widen its own boundary) and make the
#: boundary meaningless. An unrestricted project trusts its host as the owner's proxy, as before.
SCOPE_OPERATIONS = frozenset({'project.open', 'project.init', 'project.close', 'project.policy_write'})


def external_refusal(operation_id: str, group: str, caller: str) -> str:
    """The sentence refusing one external call under the open project's boundary, or ``''``.

    A project with no ``agents.allowed_groups`` (every project created before the field existed) is
    unrestricted. The boundary is read from ``project.json`` at CALL time, so an owner who edits the
    file changes what the host may do on its next request — no restart, no second copy in memory.
    """
    if str(caller or '') not in EXTERNAL_CALLERS:
        return ''
    project = active_project()
    if project is None:
        return ''
    try:
        allowed = project.policy()['allowed_groups']
    except ProjectError as exc:
        return exc.message
    if not allowed:
        return ''
    if operation_id in SCOPE_OPERATIONS:
        return f'{operation_id} changes the open project or what it allows; that is its owner’s act'
    if str(group) not in allowed:
        return f'{operation_id} is outside this project’s agent boundary ({", ".join(allowed)})'
    return ''


def _refuse_switch_while_busy() -> None:
    """A switch moves the canvas file AND the run ledger, so nothing may be in flight.

    A live run keeps writing through the store it already holds; a parked request names a
    workflow the next project may not have. Both are refused BY NAME, and only for THIS
    account: another account's run resolves its own project.
    """
    from runtime.state import _RUN_QUEUE, account_context, run_in_flight, run_is_foreign

    if run_in_flight() and not run_is_foreign():
        raise ProjectError('project.busy', 'a run is in flight; stop it before switching projects', status=409)
    account = account_context.current()
    owner = account.user_id if account is not None else ''
    if any(str(entry.get('user_id') or '') == owner for entry in _RUN_QUEUE):
        raise ProjectError('project.busy', 'a run is queued; wait for it or cancel it first', status=409)


def _settle_before_switch() -> None:
    """Settle records this process opened while the OLD pointer is still in place.

    ``settle_orphaned_records`` looks a record up in the active ledger; after the switch it
    would search the next project's file and leave the old row 运行中 for good. A record that
    still could not be settled keeps the switch refused rather than filing it under the wrong
    project.
    """
    from runtime.state import execution_state

    from services.runs.settlement import settle_orphaned_records

    settle_orphaned_records()
    if execution_state.get('owned_records'):
        raise ProjectError('project.busy', 'a run record is still being settled; retry in a moment', status=409)


def bind(root: str | Path) -> Project:
    """Open *root* as the project the canvas, runs and exports speak for.

    Refused for a directory that is not a project, and while a run is live or parked. Every
    entry point — the browser panel, the CLI, MCP — goes through this one function, so they
    cannot disagree about what "open" means.
    """
    from runtime import paths, stores

    project = Project(root)
    project.meta()
    _refuse_switch_while_busy()
    _settle_before_switch()
    project_context.set_root(paths.scope().data_dir, project.root)
    stores.forget_project_stores()
    return project


def unbind() -> None:
    """Close the open project; the scope returns to its account tree."""
    from runtime import paths, stores

    _refuse_switch_while_busy()
    _settle_before_switch()
    project_context.clear(paths.scope().data_dir)
    stores.forget_project_stores()
