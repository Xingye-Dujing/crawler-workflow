"""The one place a Deep Agents graph is assembled.

Everything that decides *how* the agent works lives here: which backend the filesystem tools see,
which permission paths are closed, which tool calls pause for a human, and which checkpointer keeps
the turn resumable. A caller passes facts; it never passes a partially built graph, so there is one
definition to read when behaviour changes.

The account's directory is the backend root, not the export folder: skills, artifacts and any file
the agent is allowed to touch are all under one root, and the permission list is what closes the
parts it must not write.
"""

from __future__ import annotations

from pathlib import Path

from deepagents import FilesystemPermission, create_deep_agent
from deepagents.backends.filesystem import FilesystemBackend
from deepagents.middleware.summarization import create_summarization_tool_middleware


def build(
    *,
    model,
    tools,
    system_prompt: str,
    workspace_dir: str | Path,
    checkpointer,
    interrupt_on: dict | None = None,
    use_skills: bool = True,
    permissions: list | None = None,
    middleware: list | None = None,
    memory: list | None = None,
    read_only: bool = False,
):
    """Compile the harness for one account."""
    root = Path(workspace_dir)
    root.mkdir(parents=True, exist_ok=True)
    (root / 'skills').mkdir(parents=True, exist_ok=True)

    rules = list(permissions or [])
    rules.append(FilesystemPermission(operations=['write'], paths=['/skills/**'], mode='deny'))
    # The store owns memories; the generated file is read-only to the agent.
    rules.append(FilesystemPermission(operations=['write'], paths=['/memory.md'], mode='deny'))
    if read_only:
        rules.append(FilesystemPermission(operations=['write'], paths=['/**'], mode='deny'))

    backend = FilesystemBackend(root_dir=str(root), virtual_mode=True)
    kwargs = {
        'model': model,
        'tools': list(tools),
        'system_prompt': str(system_prompt or ''),
        'backend': backend,
        'checkpointer': checkpointer,
        'interrupt_on': dict(interrupt_on or {}),
        'permissions': rules,
        'middleware': [*list(middleware or []), create_summarization_tool_middleware(model, backend)],
    }
    if use_skills:
        kwargs['skills'] = ['./skills/']
    if memory:
        kwargs['memory'] = list(memory)
    return create_deep_agent(**kwargs)
