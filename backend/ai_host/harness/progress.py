"""Bounded progress from a long tool into the turn's event stream.

A tool may report a stage, a done/total pair or one output line. The runner adds LangGraph's
``custom`` stream mode, so a report becomes a ``tool_progress`` event next to ``tool_start`` and
``tool_result``; the panel draws a thin line and one line of tail. Nothing here invents a
percentage: a tool with no total reports a stage and the panel keeps its moving trace.

Reports are throttled per tool (four per second) because a chat is read, not watched, and the
durable event log replays every row on reattach.
"""

from __future__ import annotations

import time

from langgraph.config import get_stream_writer


def reporter_for(tool: str):
    """A report callable for *tool*, or ``None`` outside a graph run."""
    try:
        writer = get_stream_writer()
    except Exception:  # not inside a LangGraph run (a unit test, a direct handler call)
        return None
    if writer is None:
        return None
    last = [0.0]

    def report(*, stage: str = '', done: int | None = None, total: int | None = None, note: str = '') -> None:
        now = time.monotonic()
        if now - last[0] < 0.25:
            return
        last[0] = now
        payload = {
            'type': 'tool_progress',
            'tool': str(tool or ''),
            'stage': str(stage or '')[:80],
            'note': str(note or '')[:200],
        }
        if done is not None:
            payload['done'] = max(0, int(done))
        if total is not None:
            payload['total'] = max(0, int(total))
        writer(payload)

    return report
