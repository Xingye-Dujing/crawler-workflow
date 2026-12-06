"""The controls a turn needs besides tools: ask, approve, plan, propose an artifact.

These are engine-level, not domain tools: they do not read a dataset or write a workflow, they talk
to the person or hand the UI something to render. That is why they live here instead of in
``ai/tools`` — the domain registry must stay a list of things that act on the project.

``ask_user_question`` and ``request_approval`` pause the graph with ``interrupt`` and return the
resume value, so the answer is part of the same thread (a restart still sees the card).
``update_plan`` and
``present_artifact`` return JSON that the runner turns into the panel's ``plan`` and ``artifact``
events; the artifact itself is persisted by the projector, which owns the store.
"""

from __future__ import annotations

import json
import uuid

from langchain_core.tools import tool
from langgraph.types import interrupt


@tool
def ask_user_question(
    question: str,
    header: str = '',
    options: list[str] | None = None,
    allow_custom: bool = True,
) -> str:
    """Ask the user ONE question and wait for the answer. Use it when a choice cannot be inferred
    from the project (which dataset, which platform, which of two legal shapes), never for a
    question whose answer a read tool could find. Returns the user's answer as text."""
    call_id = f'ask_{uuid.uuid4().hex[:12]}'
    answer = interrupt(
        {
            'call_id': call_id,
            'header': str(header or ''),
            'question': str(question or ''),
            'options': [str(option) for option in (options or [])],
            'allow_custom': bool(allow_custom),
        }
    )
    if isinstance(answer, (dict, list)):
        return json.dumps(answer, ensure_ascii=False)
    return str(answer if answer is not None else '')


_DENY = {'deny', 'denied', 'reject', 'rejected', 'no', 'false', '0', '拒绝', '不允许'}


def approval_verdict(value) -> bool:
    """Whether a resumed approval value means "go ahead".

    The browser sends the card's chosen labels (a list of answer rows); a direct caller and the
    runner's own tests send a single string. Both shapes are folded here, so the tool's contract is
    "the user allowed it", not "the payload happened to be a dict".
    """
    if isinstance(value, dict):
        if isinstance(value.get('approved'), bool):
            return value['approved']
        selected = value.get('selected') or []
    elif isinstance(value, list):
        selected = [label for row in value if isinstance(row, dict) for label in (row.get('selected') or [])] or [
            row for row in value if isinstance(row, str)
        ]
    else:
        selected = [value]
    words = {str(label or '').strip().lower() for label in selected if str(label or '').strip()}
    return bool(words) and not words <= _DENY


@tool
def request_approval(summary: str, detail: dict | None = None) -> str:
    """Ask the user to allow one risky action before you do it (write a file, delete, run a command).
    ``summary`` says what will change; ``detail`` is the exact target/arguments. Returns whether the
    user allowed it. Do not use it for a read-only call, and never treat silence as permission."""
    call_id = f'approve_{uuid.uuid4().hex[:12]}'
    answer = interrupt(
        {
            'call_id': call_id,
            'questions': [
                {
                    'id': call_id,
                    'kind': 'approval',
                    'header': 'approval',
                    'question': str(summary or ''),
                    'options': [
                        {'label': '允许一次', 'value': 'approve'},
                        {'label': '拒绝', 'value': 'deny'},
                    ],
                    'allow_custom': False,
                    'detail': json.dumps(detail or {}, ensure_ascii=False),
                }
            ],
        }
    )
    return json.dumps({'approved': approval_verdict(answer)}, ensure_ascii=False)


@tool
def update_plan(steps: list[str]) -> str:
    """Show the user a short plan before a multi-step job. Three to six steps, each an action, not a
    status. Call it again when the plan changes; do not use it for a one-step answer."""
    return json.dumps({'steps': [str(step) for step in (steps or [])]}, ensure_ascii=False)


@tool
def present_artifact(kind: str, payload: dict, summary: str = '') -> str:
    """Propose an artifact the user applies with one click (workflow, chart_spec, memory, report,
    skill_draft …). The payload is the exact thing to apply, not a description of it. Use it when the
    user should decide, instead of writing the change directly. ``kind="ui_block"`` draws a
    read-only card/table/stat block instead of applying anything; its payload is ``{"block": <node>}``
    and the block vocabulary is in the system prompt."""
    return json.dumps(
        {
            'artifact': {
                'kind': str(kind or ''),
                'payload': payload if isinstance(payload, dict) else {},
                'summary': str(summary or ''),
            }
        },
        ensure_ascii=False,
    )


def control_tools() -> list:
    """The controls, in the order the prompt introduces them."""
    return [ask_user_question, request_approval, update_plan, present_artifact]
