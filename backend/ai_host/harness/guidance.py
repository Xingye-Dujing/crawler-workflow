"""Mid-turn guidance: a message the user types while the agent is already running.

The old engine applied ``steer`` between provider rounds. The harness has no such hand-written loop,
but LangChain's agent middleware runs *before every model call* — the same boundary. This middleware
drains the turn's queued guidance and appends it to the messages for that call, so a steer is applied
at the next round instead of waiting for the next turn.

The queue is the durable ``turn_commands`` table, not an in-memory list: a steer written by the HTTP
thread is visible to the runner thread, and a command is consumed once.
"""

from __future__ import annotations

from contextvars import ContextVar

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import HumanMessage

#: (store, turn_id) for the turn this thread is streaming. Set by the runner, read by the middleware.
_CURRENT: ContextVar[tuple | None] = ContextVar('harness_guidance', default=None)


def bind(store, turn_id: str):
    return _CURRENT.set((store, str(turn_id or '')))


def reset(token) -> None:
    _CURRENT.reset(token)


class GuidanceMiddleware(AgentMiddleware):
    def wrap_model_call(self, request, handler):
        current = _CURRENT.get()
        if current is not None:
            store, turn_id = current
            texts = [
                str(payload.get('text') or '').strip()
                for kind, payload in store.take_turn_commands(turn_id)
                if str(kind) == 'steer' and str(payload.get('text') or '').strip()
            ]
            if texts:
                request = request.override(
                    messages=[*request.messages, HumanMessage(content='用户在你执行期间补充：' + '\n'.join(texts))]
                )
        return handler(request)
