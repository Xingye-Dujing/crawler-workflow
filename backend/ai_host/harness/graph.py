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


def _last_user_content(state) -> object:
    """The user's content of this turn, as the runtime prompt source."""
    messages = state.get('messages') if isinstance(state, dict) else None
    for message in reversed(list(messages or ())):
        if isinstance(message, dict):
            if str(message.get('role') or '') == 'user':
                return message.get('content')
            continue
        if str(getattr(message, 'type', '') or '') in ('human', 'user'):
            return getattr(message, 'content', '')
    return ''


def build_runtime(*, events_for, cancel_event=None, checkpointer=None):
    """Compile the one-node graph a turn runs on when the owner picked an external agent.

    The node is the runtime, not a model: it starts the CLI, prompts it and emits the product's own
    events. Keeping it a LangGraph node (rather than a second driver) is what keeps stop, retry,
    branch, the durable event log and the SSE reattach working unchanged.
    """
    from langgraph.graph import END, START, MessagesState, StateGraph

    def runtime_node(state, config):
        from langgraph.config import get_stream_writer

        try:
            writer = get_stream_writer()
        except Exception:  # not inside a streaming run (a direct node call in a test)
            writer = None
        configurable = (config or {}).get('configurable') or {}
        turn_id = str(configurable.get('turn_id') or '')
        content = _last_user_content(state)
        for event in events_for(content, turn_id, cancel_event):
            if writer is not None and isinstance(event, dict):
                writer(event)
        return {'messages': []}

    graph = StateGraph(MessagesState)
    graph.add_node('runtime', runtime_node)
    graph.add_edge(START, 'runtime')
    graph.add_edge('runtime', END)
    return graph.compile(checkpointer=checkpointer)
