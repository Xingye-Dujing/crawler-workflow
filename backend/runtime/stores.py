"""The process-wide store singletons — the run ledger, the dataset store, the housekeeper.

These are the three lazily-opened SQLite-backed objects every route and the run worker reach
for. They live in ``runtime/``, not in ``app.py``, for one reason: a Blueprint (or a node executor
under ``nodes/``) must be able to call ``get_run_store()``/``get_dataset_store()`` WITHOUT
importing the whole Flask module, which is a cycle. ``app.py`` imports the three getters back, so
its dispatch and every existing ``app.get_run_store()`` read still resolve — and a test that
patches ``app.get_run_store`` (a function) still intercepts the app-internal bare calls, because
those look the name up in ``app``'s namespace.

The seam that the test harness rebinds is the THREE module globals below (``_RUN_STORE`` /
``_DATASET_STORE`` / ``_HOUSEKEEPER``), not copies of them. ``conftest`` writes these names on
``runtime.stores`` (``stores._RUN_STORE = <fresh tmp store>``) per test, and ``app._RUN_STORE``
reads the same object through ``app``'s ``__getattr__`` delegation. So the injection point and the
readers agree on exactly one place: this module. A write to ``app._RUN_STORE`` would create a
shadowing global in ``app`` and detach the two — which is why every store-object write site targets
``stores``, never ``app``.
"""

import contextlib
import threading

import pandas as pd

from runtime import account_context, paths, project_context
from runtime.settings import get_setting
from runtime.state import _dataset_cache, dataset_cache_key, forget_ambient
from services.accounts.errors import AccountError
from services.analysis.lexicon_store import LexiconStore
from services.biblio.store import BiblioStore
from services.datasets.store import SOURCE_UPLOAD, DatasetStore
from services.runs.housekeeping import Housekeeping
from services.runs.store import RunStore
from services.workflows.history import WorkflowHistoryStore
from services.workflows.manager import WorkflowManager

# ─── Per-account scopes ────────────────────────────────────────
#
# The system-scope slots below predate accounts and are deliberately kept as the test harness's
# injection seam (``conftest`` writes ``stores._RUN_STORE`` / ``_DATASET_STORE`` … and a test that
# patches ``app.get_run_store`` still intercepts the bare call). An account gets its own slot in
# this registry instead, because its stores point at ``data/users/<id>/`` and must never be shared
# with the local owner or with another account. Slots are created on first use and closed only by
# ``release_user`` (account deletion/disable) — never by an LRU, which could close a store a live
# run worker is still writing through.


class _UserStores:
    """One account's store objects, opened lazily and guarded by this slot's lock."""

    def __init__(self, user_id: str):
        self.user_id = user_id
        self._lock = threading.RLock()
        self._run = None
        self._dataset = None
        self._biblio = None
        self._workflow_history = None
        self._workflow_manager = None
        self._housekeeper = None

    def run_store(self) -> RunStore:
        with self._lock:
            wanted = paths.active_for(self.user_id).ensure().runs_db
            if self._run is None or self._run.db_path != wanted:
                # The account opened or closed a project: its runs moved to another ledger. The old
                # handle is RELEASED, not closed — a concurrent request may still be reading it, and
                # closing under that reader answers “Cannot operate on a closed database”. sqlite3
                # closes the connection itself when the last reference goes.
                self._run = RunStore(wanted)
                self._housekeeper = None
        return self._run

    def dataset_store(self) -> DatasetStore:
        with self._lock:
            wanted = paths.active_for(self.user_id).ensure().datasets_db
            if self._dataset is None or self._dataset.db_path != wanted:
                # Datasets follow the open project too: a project carries its tables. Released, not
                # closed, for the same reason as the ledger above.
                self._dataset = DatasetStore(wanted)
                self._housekeeper = None
        return self._dataset

    def biblio_store(self) -> BiblioStore:
        with self._lock:
            if self._biblio is None:
                self._biblio = BiblioStore(paths.for_user(self.user_id).ensure().biblio_db)
        return self._biblio

    def workflow_history_store(self) -> WorkflowHistoryStore:
        with self._lock:
            if self._workflow_history is None:
                self._workflow_history = WorkflowHistoryStore(paths.for_user(self.user_id).ensure().workflow_history_db)
        return self._workflow_history

    def workflow_manager(self) -> WorkflowManager:
        wanted = paths.active_for(self.user_id).ensure().workflow_dir
        with self._lock:
            if self._workflow_manager is None or self._workflow_manager.workflow_dir != wanted:
                self._workflow_manager = WorkflowManager(wanted)
        return self._workflow_manager

    def housekeeper(self) -> Housekeeping:
        with self._lock:
            live = paths.active_for(self.user_id)
            wanted = (live.runs_db, live.datasets_db)
            if self._housekeeper is None or (self._housekeeper.ledger, self._housekeeper.datasets) != wanted:
                # The sweep holds both stores, and a project moves both of them.
                self._housekeeper = Housekeeping(
                    self.run_store(),
                    self.dataset_store(),
                    interval_seconds=lambda: max(0, int(get_setting('housekeeping_interval_minutes'))) * 60,
                )
        return self._housekeeper

    def close(self) -> None:
        with self._lock:
            for store in (self._run, self._dataset, self._biblio, self._workflow_history):
                if store is not None:
                    with contextlib.suppress(Exception):
                        store.close()
            self._run = None
            self._dataset = None
            self._biblio = None
            self._workflow_history = None
            self._workflow_manager = None
            self._housekeeper = None

    def forget_project_stores(self) -> None:
        """Release the handles that follow a switched project so the next call opens its own files.

        Released rather than closed on purpose: a concurrent request may still hold the old
        store, and closing under it answers “Cannot operate on a closed database”. ``sqlite3``
        closes the connection when the last reference goes, i.e. when no reader is left.
        """
        with self._lock:
            self._housekeeper = None
            self._run = None
            self._dataset = None


_USER_STORES: dict[str, _UserStores] = {}
_USER_STORES_LOCK = threading.RLock()

#: In-flight HTTP requests per account (``enter_request``/``leave_request`` in ``api.auth``), and
#: the accounts whose release was asked for while one was running. An ordinary request holds a
#: store handle for the length of its body; closing that handle under it was a 500 mid-write.
_REQUEST_USERS: dict[str, int] = {}
_DEFERRED_RELEASE: set = set()
_REQUEST_LOCK = threading.Lock()

#: Ids whose tree was moved to the trash by a DELETE that is still in progress (or has finished).
#: Permanent for the life of the process because a deleted id is never handed out again: keeping it
#: costs one string, and it closes the window in which a thread that was already running could open
#: a store for the account while ``shutil.move`` is moving its tree — which would ``ensure()`` a
#: fresh, ownerless ``data/users/<id>/`` that no later cleanup knows about.
_RETIRED: set[str] = set()


def _user_slot() -> _UserStores | None:
    """The slot of the account this thread speaks for, or ``None`` for the local owner.

    Opening a store runs ``paths.for_user(id).ensure()``, so this is the ONE place that can refuse
    a gone account for every reader (routes, the run worker, the queue mirror, the clock). A slot
    that already exists was opened while its account was live, and deleting/disabling an account
    closes and forgets it (``retire_user``/``release_user``), so only slot creation needs the
    registry read.
    """
    account = account_context.current()
    if account is None:
        return None
    with _USER_STORES_LOCK:
        if account.user_id in _RETIRED:
            raise AccountError('accounts.ownerGone')
        slot = _USER_STORES.get(account.user_id)
        if slot is None:
            if not owner_is_live(account):
                raise AccountError('accounts.ownerGone')
            slot = _UserStores(account.user_id)
            _USER_STORES[account.user_id] = slot
        return slot


def owner_state(account) -> bool | None:
    """True = live, False = definitely gone/disabled, None = the registry could not answer.

    ``record_owners`` and a pending console batch can outlive the ACCOUNT: an administrator
    deleting A starts a request whose abandoned record is still in this process's map. Opening
    A's store would run ``paths.for_user(id).ensure()`` and recreate ``data/users/<deleted_id>/``
    as an ownerless tree nobody cleans up again. ``None`` is the local owner (and a no-accounts
    server has no registry to ask). A caller that DELETES state must distinguish a gone owner
    from a registry that was momentarily unreadable — the latter is retryable, not a deletion.
    """
    if account is None:
        return True
    from services.accounts.service import accounts_mode, get_account_service

    if not accounts_mode():
        return True
    try:
        row = get_account_service().store.get_user(account.user_id)
    except Exception:
        return None
    return bool(row) and str(row.get('status') or '') == 'active'


def owner_is_live(account) -> bool:
    """Conservative verdict for OPENING a store: an unknown owner is not opened.

    Callers that would otherwise destroy state (dropping an orphan record, discarding a console
    batch) must use :func:`owner_state` and retry on ``None`` instead of treating it as gone.
    """
    return owner_state(account) is True


def release_user(user_id: str, force: bool = False) -> None:
    """Close and forget one account's stores — unless a request of that account is still using them.

    The caller proves no RUN is live (``execute_lock`` plus ``_busy_run``), but a run is not the
    only holder: the owner's own 强制下线/禁用 lands while that account may be mid-upload, mid-delete
    or mid-AI-turn in an ordinary request, and closing the SQLite handle under it answered
    ``Cannot operate on a closed database`` (a 500 in the middle of a write). A live request
    therefore DEFERS the close: the last request's teardown performs it (see ``enter_request``/
    ``leave_request``). ``force`` is for account DELETION, where the tombstone and the tree move
    already own the outcome.
    """
    key = str(user_id or '')
    with _REQUEST_LOCK:
        if not force and _REQUEST_USERS.get(key, 0) > 0:
            _DEFERRED_RELEASE.add(key)
            return
        _DEFERRED_RELEASE.discard(key)
    _close_user(key)


def _close_user(key: str) -> None:
    with _USER_STORES_LOCK:
        slot = _USER_STORES.pop(key, None)
    if slot is not None:
        slot.close()
    for cache_key in [row for row in _dataset_cache if row[0] == key]:
        _dataset_cache.pop(cache_key, None)
    forget_ambient(key)


def enter_request(user_id: str) -> None:
    """Mark one HTTP request of *account* as in flight (paired with :func:`leave_request`)."""
    key = str(user_id or '')
    if not key:
        return
    with _REQUEST_LOCK:
        _REQUEST_USERS[key] = _REQUEST_USERS.get(key, 0) + 1


def leave_request(user_id: str) -> None:
    """Drop one in-flight mark; the LAST one runs a release that was deferred for this account."""
    key = str(user_id or '')
    if not key:
        return
    close = False
    with _REQUEST_LOCK:
        count = _REQUEST_USERS.get(key, 0) - 1
        if count > 0:
            _REQUEST_USERS[key] = count
        else:
            _REQUEST_USERS.pop(key, None)
            close = key in _DEFERRED_RELEASE
            _DEFERRED_RELEASE.discard(key)
    if close:
        _close_user(key)


def retire_user(user_id: str) -> None:
    """Close one account's stores and never open them again in this process.

    The delete route calls this BEFORE ``delete_user`` drops the registry row, because ``release_user``
    alone left a window the length of ``shutil.move`` in which a lingering thread saw an active row,
    rebuilt its stores and recreated the directory being moved. The tombstone is added under the same
    lock ``_user_slot`` reads, so no opener can slip between the two.
    """
    text = str(user_id or '')
    with _USER_STORES_LOCK:
        _RETIRED.add(text)
    release_user(text, force=True)


def unretire_user(user_id: str) -> None:
    """Undo :func:`retire_user` when the deletion was refused and the account still exists.

    ``delete_user`` moves the tree first and drops the row second, so a failed move leaves a live
    account whose data never left; without this the account would stay unusable until a restart.
    """
    with _USER_STORES_LOCK:
        _RETIRED.discard(str(user_id or ''))


def user_slots() -> dict:
    """A snapshot of the open per-account slots (diagnostics and tests)."""
    with _USER_STORES_LOCK:
        return dict(_USER_STORES)


def forget_project_stores() -> None:
    """Drop the handles that follow an open project, so the next call opens the new files.

    The project binding calls this after the pointer moved. It is a release, never a close:
    see :meth:`_UserStores.forget_project_stores`. Workflow files, the run ledger, the dataset
    library and exports follow the project; cookies, the AI store and schedules do not.

    The dataset read-through cache is dropped with it: its keys are account-scoped (content ids are
    hashes), so a frame read from the account library would otherwise answer a lookup the project
    library cannot find — the fallback this switch deliberately does not have.
    """
    from runtime.state import clear_cached_datasets

    slot = _user_slot()
    if slot is not None:
        slot.forget_project_stores()
        clear_cached_datasets()
        return
    global _RUN_STORE, _RUN_STORE_PROJECT, _HOUSEKEEPER, _HOUSEKEEPER_PROJECT
    global _DATASET_STORE, _DATASET_STORE_PROJECT
    with _RUN_STORE_LOCK:
        _RUN_STORE = None
        _RUN_STORE_PROJECT = None
    with _HOUSEKEEPER_LOCK:
        _HOUSEKEEPER = None
        _HOUSEKEEPER_PROJECT = None
    with _DATASET_LOCK:
        _DATASET_STORE = None
        _DATASET_STORE_PROJECT = None
    clear_cached_datasets()


# ─── Durable run state ──────────────────────────────────────────

#: The resumable-run ledger, opened on first use. The test harness rebinds this per test.
_RUN_STORE = None
_RUN_STORE_LOCK = threading.Lock()

#: The project the current handles were opened for (``''`` = the account tree). ``None`` means
#: "assigned from outside, not opened here": the test harness plants ``_RUN_STORE`` directly, and
#: a planted store must be adopted by the scope the test runs in, never replaced under it. A store
#: this module opens always carries a mark, so a project pointer moved by ANOTHER process (the CLI
#: opens a project while the server runs) is noticed on the next call.
_RUN_STORE_PROJECT = None
_HOUSEKEEPER_PROJECT = None


def _project_key() -> str:
    """The open project of this thread's scope, in the one form the handles compare on."""
    return str(project_context.root(paths.scope().data_dir) or '')


def get_run_store() -> RunStore:
    """The single SQLite store behind resumable runs, opened on first use.

    Deliberately lazy: at import time nothing here is ready, and anything that
    merely imports app.py would otherwise pay for opening a connection and
    running recovery on every start.

    The ledger follows the scope's open project, so the project is re-asked on every call: a
    switch must hand back a store on the new file, never the old one. The replaced handle is
    RELEASED, not closed — a concurrent request may still be reading it, and closing under that
    reader answers “Cannot operate on a closed database”; ``sqlite3`` closes the connection when
    the last reference goes.
    """
    slot = _user_slot()
    if slot is not None:
        return slot.run_store()
    global _RUN_STORE, _RUN_STORE_PROJECT
    opened = _project_key()
    if _RUN_STORE is not None and _RUN_STORE_PROJECT in (None, opened):
        _RUN_STORE_PROJECT = opened
        return _RUN_STORE
    with _RUN_STORE_LOCK:
        if _RUN_STORE is not None and _RUN_STORE_PROJECT in (None, opened):
            _RUN_STORE_PROJECT = opened
            return _RUN_STORE
        _RUN_STORE = RunStore(paths.active().runs_db)
        _RUN_STORE_PROJECT = opened
        return _RUN_STORE


#: Retention sweep, opened on first use; it holds a handle on both stores below.
_HOUSEKEEPER = None
_HOUSEKEEPER_LOCK = threading.Lock()


def get_housekeeper() -> Housekeeping:
    """Retention sweep for run records and orphaned stored files.

    Lazy for the same reason the stores are: it holds a handle on both, and
    merely importing this module must not open a database. Rebuilt when the run
    ledger moves, because the sweep must prune the ledger that is being written.
    """
    slot = _user_slot()
    if slot is not None:
        return slot.housekeeper()
    global _HOUSEKEEPER, _HOUSEKEEPER_PROJECT
    opened = _project_key()
    if _HOUSEKEEPER is not None and _HOUSEKEEPER_PROJECT in (None, opened):
        _HOUSEKEEPER_PROJECT = opened
        return _HOUSEKEEPER
    with _HOUSEKEEPER_LOCK:
        if _HOUSEKEEPER is not None and _HOUSEKEEPER_PROJECT in (None, opened):
            _HOUSEKEEPER_PROJECT = opened
            return _HOUSEKEEPER
        _HOUSEKEEPER = Housekeeping(
            get_run_store(),
            get_dataset_store(),
            interval_seconds=lambda: max(0, int(get_setting('housekeeping_interval_minutes'))) * 60,
        )
        _HOUSEKEEPER_PROJECT = opened
        return _HOUSEKEEPER


# ─── Dataset store ──────────────────────────────────────────────

#: The store behind every persisted file (uploaded/pasted/cleaned), opened on first use.
_DATASET_STORE = None
#: Which project the current dataset store was opened for (``''`` = the account library); ``None``
#: marks a store the test harness planted, adopted by the scope it was planted in (see _RUN_STORE).
_DATASET_STORE_PROJECT = None
#: Guards both this singleton's creation and ``app``'s read-through ``_dataset_cache`` — ``app``
#: imports the very object back so the cache writers and the store creation still share one lock.
_DATASET_LOCK = threading.Lock()


def get_dataset_store() -> DatasetStore:
    """The single SQLite store behind persisted files, opened on first use.

    It follows the scope's open project: a project carries its own tables, so a switched project
    must hand back a store on the new file, never the account library behind it.
    """
    slot = _user_slot()
    if slot is not None:
        return slot.dataset_store()
    global _DATASET_STORE, _DATASET_STORE_PROJECT
    opened = _project_key()
    if _DATASET_STORE is not None and _DATASET_STORE_PROJECT in (None, opened):
        _DATASET_STORE_PROJECT = opened
        return _DATASET_STORE
    with _DATASET_LOCK:
        if _DATASET_STORE is not None and _DATASET_STORE_PROJECT in (None, opened):
            _DATASET_STORE_PROJECT = opened
            return _DATASET_STORE
        _DATASET_STORE = DatasetStore(paths.active().datasets_db)
        _DATASET_STORE_PROJECT = opened
        return _DATASET_STORE


# ─── Lexicon store ──────────────────────────────────────────────

#: The user-editable word lists (stopwords + jieba domain terms), opened on first use.
_LEXICON_STORE = None
_LEXICON_LOCK = threading.Lock()


def get_lexicon_store() -> LexiconStore:
    """The single store behind the editable lexicons, opened on first use."""
    global _LEXICON_STORE
    if _LEXICON_STORE is None:
        with _LEXICON_LOCK:
            if _LEXICON_STORE is None:
                _LEXICON_STORE = LexiconStore()
    return _LEXICON_STORE


# ─── Bibliometrics projects and snapshots ───────────────────────

#: Named subjects of study and the bibliometrics tables captured from a run.
_BIBLIO_STORE = None
_BIBLIO_LOCK = threading.Lock()


def get_biblio_store() -> BiblioStore:
    """The single store behind the bibliometrics workspace, opened on first use."""
    slot = _user_slot()
    if slot is not None:
        return slot.biblio_store()
    global _BIBLIO_STORE
    if _BIBLIO_STORE is None:
        with _BIBLIO_LOCK:
            if _BIBLIO_STORE is None:
                _BIBLIO_STORE = BiblioStore()
    return _BIBLIO_STORE


# ─── Canvas history ────────────────────────────────────────────

#: Named whole-canvas snapshots and the per-workflow layout baseline.
_WORKFLOW_HISTORY_STORE = None
_WORKFLOW_HISTORY_LOCK = threading.Lock()


def get_workflow_history_store() -> WorkflowHistoryStore:
    """The single store behind canvas history, opened on first use."""
    slot = _user_slot()
    if slot is not None:
        return slot.workflow_history_store()
    global _WORKFLOW_HISTORY_STORE
    if _WORKFLOW_HISTORY_STORE is None:
        with _WORKFLOW_HISTORY_LOCK:
            if _WORKFLOW_HISTORY_STORE is None:
                _WORKFLOW_HISTORY_STORE = WorkflowHistoryStore()
    return _WORKFLOW_HISTORY_STORE


# ─── Saved canvases ────────────────────────────────────────────

#: The directory of saved workflow files. Cached like the stores above, and for the same
#: reason it lives here: the workflow routes are a Blueprint and the run orchestration is an
#: engine module, and neither may import ``app`` to reach a canvas on disk.
_WORKFLOW_MANAGER = None
_WORKFLOW_MANAGER_LOCK = threading.Lock()


def get_workflow_manager() -> WorkflowManager:
    """The single reader/writer of the current scope's workflow directory."""
    slot = _user_slot()
    if slot is not None:
        return slot.workflow_manager()
    global _WORKFLOW_MANAGER
    wanted = WorkflowManager.default_dir()
    if _WORKFLOW_MANAGER is None or _WORKFLOW_MANAGER.workflow_dir != wanted:
        with _WORKFLOW_MANAGER_LOCK:
            if _WORKFLOW_MANAGER is None or _WORKFLOW_MANAGER.workflow_dir != wanted:
                _WORKFLOW_MANAGER = WorkflowManager()
    return _WORKFLOW_MANAGER


#: The read-through cache of loaded frames (``_dataset_cache``, from ``state``) is bounded so a
#: long session does not hold every file it ever opened; the store stays the source of truth.
_DATASET_CACHE_MAX = 24


def _cache_dataset(dataset_id: str, df: pd.DataFrame):
    """Remember a frame for a while. Bounded, because the store is not."""
    key = dataset_cache_key(dataset_id)
    with _DATASET_LOCK:
        _dataset_cache[key] = df
        while len(_dataset_cache) > _DATASET_CACHE_MAX:
            _dataset_cache.pop(next(iter(_dataset_cache)), None)


def register_dataset_result(df: pd.DataFrame, name: str = 'dataset', source: str = SOURCE_UPLOAD) -> tuple[str, bool]:
    """Persist a frame and return ``(dataset_id, stored)``.

    Content-addressed, so handing over the same rows twice reuses one copy instead of piling up
    duplicates of a file somebody re-uploads every run. ``stored`` answers whether this call
    actually wrote a copy — the upload response uses it instead of claiming a new write for a
    file the store already had.
    """
    meta = get_dataset_store().put(df, name=str(name), source=source)
    _cache_dataset(meta['dataset_id'], df)
    return meta['dataset_id'], bool(meta.get('stored'))


def _register_dataset(df: pd.DataFrame, name: str = 'dataset', source: str = SOURCE_UPLOAD) -> str:
    """Persist a frame and return its id; the thin form for callers that need no write fact."""
    return register_dataset_result(df, name=name, source=source)[0]


def _load_dataset(dataset_id: str) -> pd.DataFrame | None:
    """A persisted frame by id, or None. Cache first, then the database."""
    cached = _dataset_cache.get(dataset_cache_key(dataset_id))
    if cached is not None:
        return cached
    df = get_dataset_store().get(dataset_id)
    if df is not None:
        _cache_dataset(dataset_id, df)
    return df


def _apply_dataset_meta(params: dict, meta: dict):
    """Write what is known about a stored file back into a node's params.

    Keeping name and row count beside the id is what later makes a file whose
    row went missing re-bindable: those two together identify it well enough
    to find the same file again under a new id.
    """
    params['dataset_id'] = meta.get('dataset_id') or ''
    params['dataset_name'] = meta.get('name') or ''
    params['row_count'] = int(meta.get('row_count') or 0)
