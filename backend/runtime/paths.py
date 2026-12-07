"""Where one scope's data lives. The single answer to "which file/database do we open?".

The app was written around one checkout-level ``data/`` tree, and every path was a ``Config``
class attribute read at import. Multi-account hosting needs the same shape *per account*, so this
module turns that tree into a value object:

* :func:`system` — the local owner's tree, read from ``Config`` **on every call**. It must not be
  cached: the test harness repoints ``Config.DATA_DIR``/``COOKIE_DIR`` through private fixtures,
  a second root is selected with ``CRAWLER_DATA_ROOT``, and a frozen copy would keep opening the
  user's real database after the switch.
* :func:`for_user` — ``<DATA_DIR>/users/<user_id>/…``, a pure string-join, never cached. The id is
  server-generated and shape-checked here, so a username can never become a path segment.
* :func:`scope` — whoever :mod:`runtime.account_context` says this thread speaks for; ``None``
  means the local owner. **No project applied.**
* :func:`active` — that scope **with its open ``.cixi/`` project overlaid**. Workflows, the run
  ledger and exports follow the project, so the canvas, the CLI and an external agent edit the same
  files; cookies, datasets and AI state stay with the account. :func:`active_for` is the same answer
  for a named account, for a store slot opened on its behalf rather than the caller's.

Machine-level state is deliberately NOT part of this object: trained models and
``model_registry.json``, the jieba dictionary, the editable lexicons and ``settings.json`` stay
global, because one process has one of each (a jieba dictionary can only be loaded once) and they
describe the machine, not a person.
"""

import os
import re
from dataclasses import dataclass, replace

from core.config import Config

from runtime import account_context, project_context

#: The shape :mod:`services.accounts` mints (``u_`` + 12 hex). Checked wherever an id enters a
#: filesystem path; an id read from a cookie or a database row is still untrusted input.
USER_ID_RE = re.compile(r'^u_[0-9a-f]{12}$')

_TRASH = '.trash'


@dataclass(frozen=True)
class DataPaths:
    """Every file and directory one scope owns."""

    data_dir: str
    cookie_dir: str
    export_dir: str
    workflow_dir: str
    checkpoint_dir: str
    profile_dir: str
    harvest_dir: str
    reusable_dir: str
    runs_db: str
    datasets_db: str
    history_db: str
    workflow_history_db: str
    biblio_db: str
    locks_json: str
    schedules_json: str
    #: Account/exit pool health, bindings and the rotation audit trail (``services.pool``).
    #: One file per tree for the same reason every other store is: an account's logins and
    #: the record of which of them burned are the same person's data.
    pool_db: str
    #: The AI workspace: conversations, agent runs, user skills, installed plugins and
    #: uploaded attachments. Per account for the same reason runs and datasets are — the
    #: transcript contains crawled text, and one account must never read another's.
    ai_db: str
    ai_files_dir: str
    ai_plugins_dir: str
    #: The user's own task list (the TODO panel). Per account because a list is a person's notes;
    #: project items carry a project tag rather than living in the project directory.
    todos_db: str
    #: The user's knowledge base: notes, excerpts and annotations, account-level with a project
    #: tag. Its own database because it is searched (FTS5) and outlives any one conversation.
    knowledge_db: str
    #: The AI's Python extension surface: saved scripts (shared by the AI tools and the canvas's
    #: Python node) and the files those scripts read/write. Per account, because a script can read
    #: that account's datasets and its output is that person's work.
    python_scripts_db: str
    python_workspace_dir: str
    #: The AI workspace's real browser: the screenshots it took and the ledger of sources it read.
    #: Per account for the same reason the transcript is — a shot of a logged-in page is that
    #: person's data. No Chrome profile lives here: the visitor launches on a throwaway profile.
    ai_browser_dir: str

    def ensure(self) -> 'DataPaths':
        """Create the directories this scope needs. Idempotent, called when an account is created
        and again on first use (a user may have deleted the tree by hand)."""
        for directory in (
            self.data_dir,
            self.cookie_dir,
            self.export_dir,
            self.workflow_dir,
            self.checkpoint_dir,
            self.profile_dir,
            self.harvest_dir,
            self.reusable_dir,
            self.ai_files_dir,
            self.ai_plugins_dir,
            self.python_workspace_dir,
            self.ai_browser_dir,
        ):
            os.makedirs(directory, exist_ok=True)
        return self


def system() -> DataPaths:
    """The local owner's (pre-accounts) tree, read live from ``Config``."""
    data_dir = Config.DATA_DIR
    return DataPaths(
        data_dir=data_dir,
        cookie_dir=Config.COOKIE_DIR,
        export_dir=Config.EXPORT_DIR,
        workflow_dir=Config.WORKFLOW_DIR,
        checkpoint_dir=Config.LLM_CHECKPOINT_DIR,
        profile_dir=Config.BROWSER_PROFILE_DIR,
        harvest_dir=Config.HARVEST_DIR,
        reusable_dir=Config.REUSABLE_DIR,
        runs_db=Config.RUNS_DB,
        datasets_db=Config.DATASETS_DB,
        history_db=os.path.join(data_dir, 'history.db'),
        workflow_history_db=Config.WORKFLOW_HISTORY_DB,
        biblio_db=Config.BIBLIO_DB,
        locks_json=os.path.join(data_dir, 'locks.json'),
        schedules_json=os.path.join(data_dir, 'schedules.json'),
        pool_db=os.path.join(data_dir, 'pool.db'),
        ai_db=os.path.join(data_dir, 'ai.db'),
        ai_files_dir=os.path.join(data_dir, 'ai_files'),
        ai_plugins_dir=os.path.join(data_dir, 'ai_plugins'),
        todos_db=os.path.join(data_dir, 'todos.db'),
        knowledge_db=os.path.join(data_dir, 'knowledge.db'),
        python_scripts_db=os.path.join(data_dir, 'python_scripts.db'),
        python_workspace_dir=os.path.join(data_dir, 'ai_python'),
        ai_browser_dir=os.path.join(data_dir, 'ai_browser'),
    )


def users_root() -> str:
    """Where all account trees live. Under ``DATA_DIR`` so ``CRAWLER_DATA_ROOT`` moves them too."""
    return os.path.join(Config.DATA_DIR, 'users')


def model_registry_json() -> str:
    """``data/model_registry.json`` — the trained models one machine offers, system-level.

    The filename lives HERE because two readers need to agree on it: the picker
    (``services.models.catalog.legacy_rows``) shows the friendly name, the analysis executor looks
    the path back up. Spelled twice, a move means the 模型对比 chart quietly groups by folder
    basename instead of the name the operator registered — a label that is no longer the user's word.
    """
    return os.path.join(Config.DATA_DIR, 'model_registry.json')


def models_manifest_dir() -> str:
    """``data/models/`` — per-model ``<id>/model.json`` manifests, system-level like the registry.

    The sklearn ``.pkl`` classifiers already live here, so a directory is a model only when it holds
    a manifest; a stray pickle is never mistaken for a deployable checkpoint.
    """
    return os.path.join(Config.DATA_DIR, 'models')


def trash_root() -> str:
    """Deleted accounts are moved here, never deleted in place."""
    return os.path.join(users_root(), _TRASH)


def user_root(user_id: str) -> str:
    """One account's tree root, with the id validated (it is a path segment)."""
    text = str(user_id or '')
    if not USER_ID_RE.match(text):
        raise ValueError(f'Invalid account id: {user_id!r}')
    return os.path.join(users_root(), text)


def for_user(user_id: str) -> DataPaths:
    """An account's own tree. Names mirror :func:`system` so a caller switches scope by asking
    this module, not by rebuilding a path."""
    root = user_root(user_id)
    return DataPaths(
        data_dir=root,
        cookie_dir=os.path.join(root, 'cookies'),
        export_dir=os.path.join(root, 'exports'),
        workflow_dir=os.path.join(root, 'workflows'),
        checkpoint_dir=os.path.join(root, 'checkpoints'),
        profile_dir=os.path.join(root, 'chrome_profile'),
        harvest_dir=os.path.join(root, 'harvest'),
        reusable_dir=os.path.join(root, 'reusable_nodes'),
        runs_db=os.path.join(root, 'runs.db'),
        datasets_db=os.path.join(root, 'datasets.db'),
        history_db=os.path.join(root, 'history.db'),
        workflow_history_db=os.path.join(root, 'workflow_history.db'),
        biblio_db=os.path.join(root, 'biblio.db'),
        locks_json=os.path.join(root, 'locks.json'),
        schedules_json=os.path.join(root, 'schedules.json'),
        pool_db=os.path.join(root, 'pool.db'),
        ai_db=os.path.join(root, 'ai.db'),
        ai_files_dir=os.path.join(root, 'ai_files'),
        ai_plugins_dir=os.path.join(root, 'ai_plugins'),
        todos_db=os.path.join(root, 'todos.db'),
        knowledge_db=os.path.join(root, 'knowledge.db'),
        python_scripts_db=os.path.join(root, 'python_scripts.db'),
        python_workspace_dir=os.path.join(root, 'ai_python'),
        ai_browser_dir=os.path.join(root, 'ai_browser'),
    )


def active() -> DataPaths:
    """The paths of the scope this thread speaks for, with its open project applied."""
    account = account_context.current()
    return active_for(account.user_id) if account is not None else active_for('')


def scope() -> DataPaths:
    """The scope's own tree, **before** an open project overlays it.

    The project pointer and anything that must keep talking about the account itself (cookies,
    datasets, the pointer file, account deletion) read this, never :func:`active`.
    """
    account = account_context.current()
    return for_user(account.user_id) if account is not None else system()


def for_account(account: str) -> DataPaths:
    """One account id's tree, with ``''`` or ``default`` meaning the local owner."""
    key = str(account or '').strip()
    return system() if key in ('', 'default') else for_user(key)


def active_for(user_id: str) -> DataPaths:
    """One account's tree with ITS open project applied (``''`` is the local owner)."""
    base = for_user(user_id) if user_id else system()
    opened = project_context.root(base.data_dir)
    if opened is None:
        return base
    meta = opened / project_context.DIR
    return replace(
        base,
        workflow_dir=str(meta / 'workflows'),
        runs_db=str(meta / 'runs' / 'runs.db'),
        datasets_db=str(meta / 'datasets' / 'datasets.db'),
        export_dir=str(meta / 'exports'),
    )
