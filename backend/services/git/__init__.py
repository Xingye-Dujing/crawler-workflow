"""Git as one bounded, shell-free service over the open project.

Three rules decide every function here:

* **argv only.** A command is a list of arguments handed to the git binary directly; nothing is
  ever given to a shell, so a branch name or a path cannot become a second command.
* **The repository is chosen, never assumed.** An explicit path, else the open project. The
  install directory is never a default: managing the running program's own checkout is not the
  same act as managing the user's project.
* **Every refusal is named.** No git binary, no repository, a path that escapes the root, a
  branch name git itself rejects, a non-fast-forward pull: each answers a catalogue key.

The writable verbs are declared once in :data:`WRITE_ACTIONS` and their argv is built by
:func:`argv_for`; the panel shows that argv before asking, and the execution runs the same list.
One lock per repository serializes writes, and output is read as BYTES then decoded (a piped child
on Windows writes the console code page, not UTF-8).
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path, PurePosixPath

from core.procs import popen_kwargs

TIMEOUT = 30
#: One answer's cap; a diff of a whole binary blob is not something a panel should carry.
MAX_OUTPUT = 200_000
MAX_DIFF_CHARS = 60_000

#: The verbs a panel may preview and run. Read verbs (status/diff/log/branches) are not here:
#: they take no confirmation and change nothing.
WRITE_ACTIONS = (
    'stage',
    'unstage',
    'discard',
    'commit',
    'amend',
    'stash',
    'pull',
    'push',
    'checkout',
    'branch_create',
    'init',
)

_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()

#: ``https://user:token@host/`` in git's own messages: the token is the one thing that must never
#: reach a log, a tool result or the panel.
_CREDENTIALS = re.compile(r'(https?://)[^@\s/]+@')


class GitError(ValueError):
    """A named refusal: ``key`` is the catalogue id the panel and tools show."""

    def __init__(self, key: str, **params):
        self.key = str(key)
        self.params = dict(params)
        super().__init__(self.key)


def _lock(root: str) -> threading.RLock:
    with _LOCKS_GUARD:
        return _LOCKS.setdefault(str(root), threading.RLock())


def binary() -> str:
    found = str(os.environ.get('CIXI_GIT_BIN') or '').strip() or shutil.which('git')
    if not found:
        raise GitError('git.missing')
    return found


def _env() -> dict:
    env = dict(os.environ)
    env.update(
        {
            # Never wait for a password on a pipe: a prompt would hang the turn.
            'GIT_TERMINAL_PROMPT': '0',
            'GIT_PAGER': 'cat',
            'GIT_EDITOR': 'true',
        }
    )
    return env


def _redact(text: str) -> str:
    return _CREDENTIALS.sub(r'\1***@', str(text or ''))


def _decode(raw: bytes) -> str:
    return _redact((raw or b'').decode('utf-8', 'replace'))


def _run(argv: list[str], cwd: str, timeout: int = TIMEOUT) -> dict:
    """One git call, no lock (composites hold it across their steps)."""
    command = [binary(), '-c', 'core.quotepath=false', *[str(item) for item in argv]]
    try:
        proc = subprocess.run(
            command,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout,
            check=False,
            env=_env(),
            **popen_kwargs(),
        )
    except subprocess.TimeoutExpired as exc:
        raise GitError('git.timeout', seconds=timeout) from exc
    except OSError as exc:
        raise GitError('git.missing') from exc
    out, err = _decode(proc.stdout), _decode(proc.stderr)
    return {
        'ok': proc.returncode == 0,
        'exit_code': int(proc.returncode),
        'command': ['git', *[str(item) for item in argv]],
        'stdout': out[:MAX_OUTPUT],
        'stderr': err[:MAX_OUTPUT],
        'truncated': len(out) > MAX_OUTPUT or len(err) > MAX_OUTPUT,
    }


def run(argv: list[str], root: str, timeout: int = TIMEOUT) -> dict:
    with _lock(root):
        return _run(argv, root, timeout)


def _ensure(answer: dict, key: str = 'git.failed') -> dict:
    if not answer['ok']:
        raise GitError(key, detail=(answer['stderr'] or answer['stdout']).strip()[:300])
    return answer


def root_for(start: str = '') -> str:
    """The repository top level: an explicit path, else the open project. Never the install dir."""
    from services.projects.store import active_project

    candidate = str(start or '').strip()
    if not candidate:
        project = active_project()
        if project is None:
            raise GitError('git.noRepo')
        candidate = str(project.root)
    resolved = Path(candidate).expanduser()
    if not resolved.is_dir():
        raise GitError('git.notFound', path=str(resolved))
    answer = _run(['rev-parse', '--show-toplevel'], str(resolved))
    if not answer['ok']:
        raise GitError('git.notRepo', path=str(resolved))
    return answer['stdout'].strip()


# ─── reads ───────────────────────────────────────────────────────────────


def _parse_branch(line: str) -> dict:
    branch = {'name': '', 'upstream': '', 'ahead': 0, 'behind': 0}
    head = line.strip()
    for prefix in ('No commits yet on ', 'Initial commit on '):
        if head.startswith(prefix):
            branch['name'] = head[len(prefix) :]
            return branch
    name, _, rest = head.partition('...')
    branch['name'] = name
    branch['upstream'] = rest.split(' [', 1)[0]
    counts = re.search(r'\[([^\]]*)\]', rest)
    if counts:
        for part in counts.group(1).split(','):
            key, _, value = part.strip().partition(' ')
            if key in ('ahead', 'behind'):
                with contextlib.suppress(ValueError):
                    branch[key] = int(value)
    return branch


def _parse_status(text: str) -> tuple[dict, list[dict]]:
    branch = {'name': '', 'upstream': '', 'ahead': 0, 'behind': 0}
    changes: list[dict] = []
    parts = text.split('\0')
    index = 0
    while index < len(parts):
        item = parts[index]
        index += 1
        if not item:
            continue
        if item.startswith('## '):
            branch = _parse_branch(item[3:])
            continue
        if len(item) < 4:
            continue
        code, path = item[:2], item[3:]
        if 'R' in code or 'C' in code:
            original = parts[index] if index < len(parts) else ''
            index += 1
            path = f'{original} -> {path}'
        changes.append(
            {
                'path': path,
                'index': code[0],
                'worktree': code[1],
                'staged': code[0] not in (' ', '?'),
                'untracked': code == '??',
            }
        )
    return branch, changes


def status(root: str) -> dict:
    answer = _ensure(run(['status', '--porcelain=v1', '-z', '--branch'], root))
    branch, changes = _parse_status(answer['stdout'])
    return {'root': root, 'branch': branch, 'changes': changes, 'clean': not changes}


def branches(root: str) -> dict:
    answer = _ensure(run(['branch', '--format=%(refname:short)'], root))
    current = status(root)['branch']['name']
    names = [line.strip() for line in answer['stdout'].splitlines() if line.strip()]
    return {'current': current, 'branches': names}


def log(root: str, limit: int = 20) -> list[dict]:
    answer = run(['log', '--oneline', '--decorate', '-n', str(max(1, min(int(limit or 20), 100)))], root)
    if not answer['ok']:
        if 'does not have any commits' in answer['stderr']:
            return []
        _ensure(answer)
    rows = []
    for line in answer['stdout'].splitlines():
        short, _, subject = line.partition(' ')
        # ``--decorate`` puts ``(HEAD -> main, origin/main)`` between the hash and the subject.
        subject = re.sub(r'^\([^)]*\)\s*', '', subject)
        rows.append({'commit': short, 'subject': subject})
    return rows


def diff(root: str, path: str = '', staged: bool = False) -> dict:
    argv = ['diff', '--no-color']
    if staged:
        argv.append('--cached')
    if str(path or '').strip():
        argv += ['--', str(path)]
    answer = _ensure(run(argv, root))
    text = answer['stdout']
    return {
        'diff': text[:MAX_DIFF_CHARS],
        'truncated': answer['truncated'] or len(text) > MAX_DIFF_CHARS,
        'command': answer['command'],
    }


def repo_of(start: str = '') -> dict:
    """The panel's first read: root, branch, changes, branches and recent log in one answer."""
    root = root_for(start)
    current = status(root)
    return {
        'root': root,
        'branch': current['branch'],
        'changes': current['changes'],
        'clean': current['clean'],
        'branches': branches(root)['branches'],
        'log': log(root, 10),
    }


# ─── the one argv builder ────────────────────────────────────────────────


def _paths(root: str, items) -> list[str]:
    """Repository-relative paths only: no absolute path, no climb, no drive prefix."""
    base = Path(root).resolve()
    out = []
    for item in items or ():
        text = str(item or '').strip().replace('\\', '/')
        if not text or ':' in text or text.startswith('/'):
            raise GitError('git.badPath', path=text)
        if '..' in PurePosixPath(text).parts:
            raise GitError('git.badPath', path=text)
        target = (base / text).resolve()
        if target != base and base not in target.parents:
            raise GitError('git.badPath', path=text)
        out.append(text)
    if not out:
        raise GitError('git.noPaths')
    return out


def _check_branch(root: str, name: str) -> str:
    text = str(name or '').strip()
    if not text:
        raise GitError('git.badBranch', name=text)
    answer = _run(['check-ref-format', '--branch', text], root)
    if not answer['ok']:
        raise GitError('git.badBranch', name=text)
    return text


def _message(args: dict) -> str:
    text = str((args or {}).get('message') or '').strip()
    if not text:
        raise GitError('git.emptyMessage')
    return text


def argv_for(action: str, root: str, args: dict | None = None) -> list[str]:
    """The exact argv one write action runs. The panel shows this list before it asks."""
    args = args or {}
    verb = str(action or '')
    if verb == 'stage':
        return ['add', '--', *_paths(root, args.get('paths'))]
    if verb == 'unstage':
        return ['restore', '--staged', '--', *_paths(root, args.get('paths'))]
    if verb == 'discard':
        return ['restore', '--', *_paths(root, args.get('paths'))]
    if verb == 'commit':
        return ['commit', '-m', _message(args)]
    if verb == 'amend':
        return ['commit', '--amend', '-m', _message(args)]
    if verb == 'stash':
        text = str(args.get('message') or '').strip()
        return ['stash', 'push', *(['-m', text] if text else [])]
    if verb == 'pull':
        # A merge or a rebase is the user's decision; only a fast-forward is automatic.
        return ['pull', '--ff-only']
    if verb == 'push':
        return ['push']
    if verb == 'checkout':
        return ['checkout', _check_branch(root, args.get('branch'))]
    if verb == 'branch_create':
        return ['branch', _check_branch(root, args.get('branch'))]
    if verb == 'init':
        if _run(['rev-parse', '--show-toplevel'], root)['ok']:
            raise GitError('git.alreadyRepo', path=root)
        return ['init']
    raise GitError('git.badAction', action=verb)


def plan(action: str, root: str, args: dict | None = None) -> dict:
    """What the button would run, without running it."""
    return {'action': str(action), 'command': ['git', *argv_for(action, root, args)]}


def perform(action: str, root: str, args: dict | None = None) -> dict:
    """Run one declared write action under the repository lock."""
    verb = str(action or '')
    if verb not in WRITE_ACTIONS:
        raise GitError('git.badAction', action=verb)
    argv = argv_for(verb, root, args)
    with _lock(root):
        answer = _ensure(_run(argv, root), FAILURE_KEYS.get(verb, 'git.failed'))
        extra: dict = {}
        if verb in ('commit', 'amend'):
            head = _run(['rev-parse', '--short', 'HEAD'], root)
            extra['commit'] = head['stdout'].strip() if head['ok'] else ''
    return {**answer, **extra}


#: One catalogue key per write verb; an unlisted one answers the generic ``git.failed``.
FAILURE_KEYS = {
    'stage': 'git.stageFailed',
    'unstage': 'git.unstageFailed',
    'discard': 'git.discardFailed',
    'commit': 'git.commitFailed',
    'amend': 'git.amendFailed',
    'stash': 'git.stashFailed',
    'pull': 'git.pullFailed',
    'push': 'git.pushFailed',
    'checkout': 'git.checkoutFailed',
    'branch_create': 'git.branchFailed',
    'init': 'git.initFailed',
}
