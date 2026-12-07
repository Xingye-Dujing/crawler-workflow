---
name: cixi-git
description: >-
  Read and change the project’s git repository: status, diff, stage, commit, branches, pull/push.
---

# git

**When to use.** Read and change the project’s git repository: status, diff, stage, commit, branches, pull/push.

**When not to.** Writes are real: show the command first, never force/clean/reset, and push or discard only with consent.

## Operations

### `git.amend`

Rewrite the last commit’s message. Rewrites history; the owner must agree first.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `root` | string | no | A repository path; omitted means the open project. |
| `message` | string | yes |  |

- CLI: `cixi git amend <message> [--root <root>] --json`
- MCP tool: `git_amend`
- HTTP: `POST /api/operations/git/amend`
- Consent: the owner must grant this exact call (`cixi approval grant <digest>`).
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `git.branch_create`

Create a branch without switching to it.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `root` | string | no | A repository path; omitted means the open project. |
| `branch` | string | yes |  |

- CLI: `cixi git branch_create <branch> [--root <root>] --json`
- MCP tool: `git_branch_create`
- HTTP: `POST /api/operations/git/branch_create`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `git.branches`

List local branches and the current one.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `root` | string | no | A repository path; omitted means the open project. |

- CLI: `cixi git branches [--root <root>] --json`
- MCP tool: `git_branches`
- HTTP: `POST /api/operations/git/branches`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `git.checkout`

Switch to an existing branch; a dirty working tree is git’s own refusal, not a force.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `root` | string | no | A repository path; omitted means the open project. |
| `branch` | string | yes |  |

- CLI: `cixi git checkout <branch> [--root <root>] --json`
- MCP tool: `git_checkout`
- HTTP: `POST /api/operations/git/checkout`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `git.commit`

Commit what is staged with a message. Say what changed; never commit because a step ended.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `root` | string | no | A repository path; omitted means the open project. |
| `message` | string | yes |  |

- CLI: `cixi git commit <message> [--root <root>] --json`
- MCP tool: `git_commit`
- HTTP: `POST /api/operations/git/commit`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `git.diff`

Read the diff of one file (or the whole tree), optionally staged. Not a substitute for git_status first.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `root` | string | no | A repository path; omitted means the open project. |
| `path` | string | no |  |
| `staged` | boolean | no |  |

- CLI: `cixi git diff [--root <root>] [--path <path>] [--staged] --json`
- MCP tool: `git_diff`
- HTTP: `POST /api/operations/git/diff`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `git.discard`

Throw away uncommitted changes in the NAMED files. Irreversible; never a cleanup sweep.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `root` | string | no | A repository path; omitted means the open project. |
| `paths` | array | yes | Repository-relative paths. |

- CLI: `cixi git discard [--root <root>] [--paths <paths>] --json`
- MCP tool: `git_discard`
- HTTP: `POST /api/operations/git/discard`
- Consent: the owner must grant this exact call (`cixi approval grant <digest>`).
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `git.init`

Initialise a repository in the project folder when it has none.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `root` | string | no | A repository path; omitted means the open project. |

- CLI: `cixi git init [--root <root>] --json`
- MCP tool: `git_init`
- HTTP: `POST /api/operations/git/init`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `git.log`

List recent commits (short hash and subject).

| argument | type | required | notes |
| --- | --- | --- | --- |
| `root` | string | no | A repository path; omitted means the open project. |
| `limit` | integer | no |  |

- CLI: `cixi git log [--root <root>] [--limit <limit>] --json`
- MCP tool: `git_log`
- HTTP: `POST /api/operations/git/log`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `git.plan`

Show the exact git command a write action would run, without running it. The user sees this before confirming.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `root` | string | no | A repository path; omitted means the open project. |
| `action` | string | yes |  |
| `paths` | array | no | Repository-relative paths. |
| `message` | string | no |  |
| `branch` | string | no |  |

- CLI: `cixi git plan <action> [--root <root>] [--paths <paths>] [--message <message>] [--branch <branch>] --json`
- MCP tool: `git_plan`
- HTTP: `POST /api/operations/git/plan`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `git.pull`

Fast-forward pull from the upstream. A merge or rebase is refused, not attempted.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `root` | string | no | A repository path; omitted means the open project. |

- CLI: `cixi git pull [--root <root>] --json`
- MCP tool: `git_pull`
- HTTP: `POST /api/operations/git/pull`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `git.push`

Push the current branch to its upstream. Publishes work: the owner must agree first.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `root` | string | no | A repository path; omitted means the open project. |

- CLI: `cixi git push [--root <root>] --json`
- MCP tool: `git_push`
- HTTP: `POST /api/operations/git/push`
- Consent: the owner must grant this exact call (`cixi approval grant <digest>`).
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `git.stage`

Stage the named files so the next commit includes them; paths are repository-relative.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `root` | string | no | A repository path; omitted means the open project. |
| `paths` | array | yes | Repository-relative paths. |

- CLI: `cixi git stage [--root <root>] [--paths <paths>] --json`
- MCP tool: `git_stage`
- HTTP: `POST /api/operations/git/stage`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `git.stash`

Park the working tree’s changes on the stash.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `root` | string | no | A repository path; omitted means the open project. |
| `message` | string | no |  |

- CLI: `cixi git stash [--root <root>] [--message <message>] --json`
- MCP tool: `git_stash`
- HTTP: `POST /api/operations/git/stash`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `git.status`

Read the repository’s branch, ahead/behind, changed files, branches and recent commits. Start here; never guess the state.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `root` | string | no | A repository path; omitted means the open project. |

- CLI: `cixi git status [--root <root>] --json`
- MCP tool: `git_status`
- HTTP: `POST /api/operations/git/status`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

### `git.unstage`

Unstage the named files, leaving their changes in the working tree.

| argument | type | required | notes |
| --- | --- | --- | --- |
| `root` | string | no | A repository path; omitted means the open project. |
| `paths` | array | yes | Repository-relative paths. |

- CLI: `cixi git unstage [--root <root>] [--paths <paths>] --json`
- MCP tool: `git_unstage`
- HTTP: `POST /api/operations/git/unstage`
- Refusals: the handler's own named refusal — read the sentence, do not retry unchanged.

## Accepting the answer

A successful call returns `{"ok": true, "result": …}`; a refusal returns `ok: false` and a stable
code with one readable sentence. Treat an unknown id, a missing column and a missing login as
answers to report, never as a reason to guess a value.
