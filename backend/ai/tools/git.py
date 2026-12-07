"""The repository as the assistant may touch it: read state, then one declared write at a time.

Every verb maps to a git argv through ``services.git``; nothing here builds a command string, and
the preview the panel shows is the same list the execution runs (``git.plan`` / ``git.perform``).
"""

from __future__ import annotations

from ai.errors import AIError
from ai.types import ToolSpec
from services import git
from services.git import GitError


def _refused(exc: GitError) -> AIError:
    return AIError(exc.key, kind='bad_request', **exc.params)


def _machine() -> None:
    from ai.workspace import refuse_machine

    refuse_machine()


def _root(args: dict) -> str:
    _machine()
    return git.root_for(str(args.get('root') or ''))


def _call(work):
    try:
        return work()
    except GitError as exc:
        raise _refused(exc) from exc


def tool_git_status(args: dict, _ctx: dict) -> dict:
    _machine()
    return _call(lambda: git.repo_of(str(args.get('root') or '')))


def tool_git_diff(args: dict, _ctx: dict) -> dict:
    root = _root(args)
    return _call(lambda: git.diff(root, str(args.get('path') or ''), bool(args.get('staged'))))


def tool_git_log(args: dict, _ctx: dict) -> dict:
    root = _root(args)
    return {'commits': _call(lambda: git.log(root, int(args.get('limit') or 20)))}


def tool_git_branches(args: dict, _ctx: dict) -> dict:
    root = _root(args)
    return _call(lambda: git.branches(root))


def _write(args: dict, action: str) -> dict:
    root = _root(args)
    return _call(lambda: git.perform(action, root, args))


def tool_git_plan(args: dict, _ctx: dict) -> dict:
    root = _root(args)
    return _call(lambda: git.plan(str(args.get('action') or ''), root, args))


def tool_git_stage(args: dict, _ctx: dict) -> dict:
    return _write(args, 'stage')


def tool_git_unstage(args: dict, _ctx: dict) -> dict:
    return _write(args, 'unstage')


def tool_git_commit(args: dict, _ctx: dict) -> dict:
    return _write(args, 'commit')


def tool_git_stash(args: dict, _ctx: dict) -> dict:
    return _write(args, 'stash')


def tool_git_pull(args: dict, _ctx: dict) -> dict:
    return _write(args, 'pull')


def tool_git_checkout(args: dict, _ctx: dict) -> dict:
    return _write(args, 'checkout')


def tool_git_branch_create(args: dict, _ctx: dict) -> dict:
    return _write(args, 'branch_create')


def tool_git_init(args: dict, _ctx: dict) -> dict:
    return _write(args, 'init')


def tool_git_push(args: dict, ctx: dict) -> dict:
    from ai.tools.shared import audit_tool

    answer = _write(args, 'push')
    audit_tool('git_push', str(answer.get('command') or ''), ctx or {})
    return answer


def tool_git_discard(args: dict, ctx: dict) -> dict:
    from ai.tools.shared import audit_tool

    answer = _write(args, 'discard')
    audit_tool('git_discard', str(answer.get('command') or ''), ctx or {})
    return answer


def tool_git_amend(args: dict, ctx: dict) -> dict:
    from ai.tools.shared import audit_tool

    answer = _write(args, 'amend')
    audit_tool('git_amend', str(answer.get('command') or ''), ctx or {})
    return answer


_ROOT = {'type': 'string', 'description': 'A repository path; omitted means the open project.'}
_PATHS = {'type': 'array', 'items': {'type': 'string'}, 'description': 'Repository-relative paths.'}

TOOLS = (
    ToolSpec(
        'git_status',
        'Read the repository’s branch, ahead/behind, changed files, branches and recent commits. '
        'Start here; never guess the state.',
        {'type': 'object', 'properties': {'root': _ROOT}},
        handler=tool_git_status,
        permission='read:project',
    ),
    ToolSpec(
        'git_diff',
        'Read the diff of one file (or the whole tree), optionally staged. Not a substitute for git_status first.',
        {
            'type': 'object',
            'properties': {'root': _ROOT, 'path': {'type': 'string'}, 'staged': {'type': 'boolean'}},
        },
        handler=tool_git_diff,
        permission='read:project',
    ),
    ToolSpec(
        'git_log',
        'List recent commits (short hash and subject).',
        {'type': 'object', 'properties': {'root': _ROOT, 'limit': {'type': 'integer'}}},
        handler=tool_git_log,
        permission='read:project',
    ),
    ToolSpec(
        'git_branches',
        'List local branches and the current one.',
        {'type': 'object', 'properties': {'root': _ROOT}},
        handler=tool_git_branches,
        permission='read:project',
    ),
    ToolSpec(
        'git_plan',
        'Show the exact git command a write action would run, without running it. The user sees '
        'this before confirming.',
        {
            'type': 'object',
            'properties': {
                'root': _ROOT,
                'action': {'type': 'string', 'enum': list(git.WRITE_ACTIONS)},
                'paths': _PATHS,
                'message': {'type': 'string'},
                'branch': {'type': 'string'},
            },
            'required': ['action'],
        },
        handler=tool_git_plan,
        permission='read:project',
    ),
    ToolSpec(
        'git_stage',
        'Stage the named files so the next commit includes them; paths are repository-relative.',
        {'type': 'object', 'properties': {'root': _ROOT, 'paths': _PATHS}, 'required': ['paths']},
        handler=tool_git_stage,
        permission='write:project',
    ),
    ToolSpec(
        'git_unstage',
        'Unstage the named files, leaving their changes in the working tree.',
        {'type': 'object', 'properties': {'root': _ROOT, 'paths': _PATHS}, 'required': ['paths']},
        handler=tool_git_unstage,
        permission='write:project',
    ),
    ToolSpec(
        'git_commit',
        'Commit what is staged with a message. Say what changed; never commit because a step ended.',
        {
            'type': 'object',
            'properties': {'root': _ROOT, 'message': {'type': 'string'}},
            'required': ['message'],
        },
        handler=tool_git_commit,
        permission='write:project',
    ),
    ToolSpec(
        'git_stash',
        'Park the working tree’s changes on the stash.',
        {'type': 'object', 'properties': {'root': _ROOT, 'message': {'type': 'string'}}},
        handler=tool_git_stash,
        permission='write:project',
    ),
    ToolSpec(
        'git_pull',
        'Fast-forward pull from the upstream. A merge or rebase is refused, not attempted.',
        {'type': 'object', 'properties': {'root': _ROOT}},
        handler=tool_git_pull,
        permission='write:project',
    ),
    ToolSpec(
        'git_checkout',
        'Switch to an existing branch; a dirty working tree is git’s own refusal, not a force.',
        {
            'type': 'object',
            'properties': {'root': _ROOT, 'branch': {'type': 'string'}},
            'required': ['branch'],
        },
        handler=tool_git_checkout,
        permission='write:project',
    ),
    ToolSpec(
        'git_branch_create',
        'Create a branch without switching to it.',
        {
            'type': 'object',
            'properties': {'root': _ROOT, 'branch': {'type': 'string'}},
            'required': ['branch'],
        },
        handler=tool_git_branch_create,
        permission='write:project',
    ),
    ToolSpec(
        'git_init',
        'Initialise a repository in the project folder when it has none.',
        {'type': 'object', 'properties': {'root': _ROOT}},
        handler=tool_git_init,
        permission='write:project',
    ),
    ToolSpec(
        'git_push',
        'Push the current branch to its upstream. Publishes work: the owner must agree first.',
        {'type': 'object', 'properties': {'root': _ROOT}},
        handler=tool_git_push,
        permission='write:project',
    ),
    ToolSpec(
        'git_discard',
        'Throw away uncommitted changes in the NAMED files. Irreversible; never a cleanup sweep.',
        {'type': 'object', 'properties': {'root': _ROOT, 'paths': _PATHS}, 'required': ['paths']},
        handler=tool_git_discard,
        permission='write:project',
    ),
    ToolSpec(
        'git_amend',
        'Rewrite the last commit’s message. Rewrites history; the owner must agree first.',
        {
            'type': 'object',
            'properties': {'root': _ROOT, 'message': {'type': 'string'}},
            'required': ['message'],
        },
        handler=tool_git_amend,
        permission='write:project',
    ),
)
