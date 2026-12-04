import json
import logging
import os
import time
import uuid

from core.atomic import replace as atomic_replace
from core.refs import sanitize_filename

from i18n import t

logger = logging.getLogger(__name__)


class WorkflowManager:
    """Saves and loads workflow configurations."""

    # A name typed in the UI reaches the filesystem, so it is capped and must
    # not be able to walk out of workflow_dir: the guard lives here, not at the
    # endpoints, so every caller inherits it.
    MAX_NAME_LENGTH = 60
    DEFAULT_NAME = 'untitled'
    #: Reading the canvas is the other half of the Windows save race: while another thread's
    #: ``os.replace`` swaps the file in, ``open()`` answers ``PermissionError`` (13). The window is
    #: milliseconds and the writer retries its rename, so a bounded retry here keeps a reload or an
    #: autosave reader from turning a whole file into a 500 (or, worse, into the “missing” answer the
    #: UI forgets a remembered canvas on).
    READ_ATTEMPTS = 10
    READ_BACKOFF = 0.01
    READ_MAX_DELAY = 0.05

    def __init__(self, workflow_dir: str = None):
        # Resolved at construction, not import: a bare ``WorkflowManager()`` (the schedules
        # picker, project export/import, provenance reads) must see the signed-in account's
        # canvas folder, not the checkout-level one. Callers that name a directory are unchanged.
        # An open ``.cixi/`` project wins: the canvas and the CLI then edit the same files.
        self.workflow_dir = workflow_dir or self.default_dir()
        os.makedirs(self.workflow_dir, exist_ok=True)

    @staticmethod
    def default_dir() -> str:
        """The account's canvas folder, or the open project's ``.cixi/workflows``."""
        from services.projects.active import workflow_dir

        return workflow_dir()

    def clean_name(self, name: str) -> str:
        """Turn a user-typed workflow name into a safe file stem."""
        clean = sanitize_filename(name)[: self.MAX_NAME_LENGTH]
        return clean or self.DEFAULT_NAME

    def path_for(self, name: str) -> str:
        return os.path.join(self.workflow_dir, f'{self.clean_name(name)}.json')

    def save(self, name: str, workflow: dict) -> str:
        clean = self.clean_name(name)
        path = self.path_for(clean)
        # The name travels inside the file too: a run reports it to the
        # execution history, and a reloaded canvas has to know its own name.
        payload = dict(workflow or {})
        payload['name'] = clean
        # Written through a temp file and then MOVED, the way every other durable store in this
        # project does (``reusable``, ``lock_store``, ``scheduling/store``) — and the way this one
        # now has to. ``open(path, 'w')`` truncates first and streams the JSON in pieces, so a
        # crash, a full disk, a ``Ctrl+C`` or an antivirus holding the file left HALF a canvas on
        # disk; ``load`` answers ``None`` for that, the UI opens an empty canvas, and the next
        # save overwrites the remainder. That is the user's own drawing, and there is no copy.
        # One temp name per WRITE, not per process: ``.tmp-{pid}`` was unique across processes and
        # shared by every thread inside one, so a save and an autosave of the same canvas wrote the
        # same temp file — the second truncated the first's bytes and ``os.replace`` published
        # whatever survived (a truncated or interleaved JSON, which ``load`` then answers ``None``
        # for: an empty canvas, silently). ``uuid4`` is what ``charts/outputs`` and the bundle writer
        # use for the same reason.
        tmp = f'{path}.tmp-{os.getpid()}-{uuid.uuid4().hex[:8]}'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        atomic_replace(tmp, path)
        logger.info(t('store.workflow_saved', path=path))
        return path

    def load(self, name: str) -> dict | None:
        """The saved payload, or ``None`` when the file is absent or not valid JSON.

        A ``PermissionError`` is retried: on Windows a reader loses to the writer's
        ``os.replace`` for a few milliseconds, and that is not a missing canvas. A handle that
        stays blocked raises after the retry, exactly as the bare ``open`` did — reporting a
        canvas as missing would make the UI forget the remembered file it still has on disk.
        """
        path = self.path_for(name)
        delay = self.READ_BACKOFF
        for attempt in range(self.READ_ATTEMPTS):
            try:
                with open(path, encoding='utf-8') as f:
                    return json.load(f)
            except PermissionError:
                if attempt == self.READ_ATTEMPTS - 1:
                    raise
                time.sleep(delay)
                delay = min(delay * 2, self.READ_MAX_DELAY)
            except (FileNotFoundError, json.JSONDecodeError):
                return None
        return None

    @staticmethod
    def _draft_nodes(draft: dict) -> list:
        """Every node on a saved canvas, serial groups included — a grouped run's members are nodes
        too, and a parameter read that skips them reports a node it simply never looked for."""
        return list(draft.get('nodes') or []) + [
            node for group in draft.get('serialGroups') or [] for node in (group.get('nodes') or [])
        ]

    def captured_params(self, name: str, node_id: str, fingerprint: str) -> tuple[dict, bool]:
        """The node's parameters, and whether they are provably the ones that ran.

        A run record stores a node's fingerprint but not its settings — the canvas file does. When
        the recomputed fingerprint matches the recorded one the parameters are the run's; when it
        does not (the canvas was rewired, or the file is gone) the caller is told so it can say
        “未核对” rather than filing a plausible-looking guess as provenance.

        Shared by the snapshot capture (``api/biblio``) and the LaTeX report: two readers of "what
        produced these rows" is how one of them starts disagreeing with the run. The report asks per
        node, so this reads the canvas once rather than once for the parameters and again for the
        fingerprint.
        """
        from services.runs.store import fingerprints_for_workflow

        if not str(name or '').strip():
            return {}, False
        draft = self.load(name)
        if not draft:
            return {}, False
        # A saved canvas keeps reusable nodes as groups; a RUN record and its captured
        # nodes use the expanded child ids. Expand before the lookup, or every method
        # paragraph/report for a reusable node would be filed as "unverified" even
        # though the file (and the fingerprint) are right there.
        from services.workflows.expand import expand_reusable_workflow

        expanded, error = expand_reusable_workflow(draft)
        if not error:
            draft = expanded
        nodes = self._draft_nodes(draft)
        node = next((n for n in nodes if isinstance(n, dict) and str(n.get('id')) == str(node_id)), None)
        if node is None:
            return {}, False
        computed = fingerprints_for_workflow({'nodes': nodes, 'connections': draft.get('connections') or []})
        verified = str(computed.get(str(node_id)) or '') == str(fingerprint or '')
        return dict(node.get('params') or {}), verified

    def exists(self, name: str) -> bool:
        """Whether this account already has a file under that name (even a corrupt one)."""
        return os.path.exists(self.path_for(name))

    def list_workflows(self) -> list:
        if not os.path.exists(self.workflow_dir):
            return []
        files = [f for f in os.listdir(self.workflow_dir) if f.endswith('.json')]
        # ``replace`` stripped EVERY occurrence: a workflow named "情感分析.json" produced
        # "情感分析.json.json" and was listed as "情感分析", whose path does not exist — a
        # permanently broken row the panel could neither open nor delete.
        return [f[: -len('.json')] for f in files]

    def describe(self) -> list:
        """One object per saved file: what the management panel draws.

        The list used to be bare stems, which forced the panel to fetch each file
        to say anything useful (and the old “打开” picker could not show what a
        name would overwrite). A corrupt file is STILL a row — with ``broken`` set —
        because the panel must be able to delete the file the loader refuses to open;
        dropping it here would strand it invisible on disk.
        """
        out = []
        for name in self.list_workflows():
            path = os.path.join(self.workflow_dir, f'{name}.json')
            entry = {'name': name, 'nodes': 0, 'labels': [], 'size': 0, 'mtime': 0, 'broken': False}
            try:
                stat = os.stat(path)
                entry['size'] = stat.st_size
                entry['mtime'] = int(stat.st_mtime)
            except OSError:
                entry['broken'] = True
            try:
                with open(path, encoding='utf-8') as f:
                    payload = json.load(f)
                nodes = (payload or {}).get('nodes') or []
                entry['nodes'] = len(nodes)
                # The name nodes are what the run records are keyed by — showing
                # them tells the user which "files" share a run history.
                entry['labels'] = sorted(
                    {
                        str((n.get('params') or {}).get('workflow_name') or '').strip()
                        for n in nodes
                        if n.get('type') == 'name' and str((n.get('params') or {}).get('workflow_name') or '').strip()
                    }
                )[:4]
            except (OSError, ValueError):
                entry['broken'] = True
            out.append(entry)
        out.sort(key=lambda e: str(e['name']).lower())
        return out

    def rename(self, old: str, new: str) -> str | None:
        """Move ``old.json`` to ``new.json``, keeping the name inside the file honest.

        Returns the new stem, or ``None`` when the old file is not there. The inner
        ``name`` field is rewritten because that is what a load reports back as the
        canvas's ambient name — a file that still says the old name would rename
        itself straight back on the next save. A taken target is refused by the
        CALLER (the route answers 409); this method never overwrites, so a rename
        cannot destroy a third workflow the way a same-name save deliberately does.
        """
        src = self.path_for(old)
        if not os.path.exists(src):
            return None
        dst = self.path_for(new)
        if os.path.exists(dst):
            raise FileExistsError(dst)
        try:
            with open(src, encoding='utf-8') as f:
                payload = json.load(f)
            payload = dict(payload or {})
            payload['name'] = self.clean_name(new)
        except ValueError:
            # A corrupt file can still be renamed (the panel may want a readable
            # name for it); keep the bytes, fix the inner name only if parseable.
            payload = None
        if payload is not None:
            # Same atomicity as ``save``: a rename that failed half-way used to leave neither
            # name readable. The new file is complete before the old one is removed.
            tmp = f'{dst}.tmp-{os.getpid()}-{uuid.uuid4().hex[:8]}'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            atomic_replace(tmp, dst)
            os.remove(src)
        else:
            # The corrupt file is moved without a rewrite, but a reader still holds the source
            # on Windows: the same retry the writer above uses keeps the rename from becoming a 500.
            atomic_replace(src, dst)
        return self.clean_name(new)

    def copy(self, name: str) -> str | None:
        """Write ``name`` a second time under the first free ``stem (N)`` name.

        Returns the new stem, or ``None`` when the source file is not there. The target is
        never an existing file — a duplicate the user asked for must not cost a third
        canvas — and the tail is reserved BEFORE the length cap for the same reason the
        project import reserves it: ``clean_name`` would otherwise cut the tail off a long
        stem and the probe would keep landing on the name that is already taken. The inner
        ``name`` is rewritten as ``rename`` does it, or the copy renames itself back on its
        next save.
        """
        src = self.path_for(name)
        if not os.path.exists(src):
            return None
        base = self.clean_name(name)
        taken = {clean.casefold() for clean in self.list_workflows()}
        candidate = base
        suffix = 2
        while candidate.casefold() in taken or os.path.exists(self.path_for(candidate)):
            tail = f' ({suffix})'
            room = max(1, self.MAX_NAME_LENGTH - len(tail))
            candidate = self.clean_name(f'{base[:room]}{tail}')
            suffix += 1
        try:
            with open(src, encoding='utf-8') as f:
                payload = dict(json.load(f) or {})
        except ValueError:
            # A corrupt file keeps its bytes: the panel only offers 复制 on a readable row,
            # but a hand-made request should still answer with a second file, not a 500.
            payload = None
        if payload is not None:
            self.save(candidate, payload)
        else:
            dst = self.path_for(candidate)
            tmp = f'{dst}.tmp-{os.getpid()}-{uuid.uuid4().hex[:8]}'
            with open(src, 'rb') as source, open(tmp, 'wb') as target:
                target.write(source.read())
                target.flush()
                os.fsync(target.fileno())
            atomic_replace(tmp, dst)
        return self.clean_name(candidate)

    def delete(self, name: str):
        path = self.path_for(name)
        if os.path.exists(path):
            os.remove(path)
