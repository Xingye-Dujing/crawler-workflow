"""The deterministic analysis door behind ``/api/analysis/run`` and ``analysis.run``.

Both callers run the same pipeline over a resolved table, so the two rules that protect it live
here rather than in one of them: a step list must be objects (a string would be walked character
by character), and an LLM-backed step is REFUSED by name because this door has no model client,
no run-level Stop and no answer cache — handing it ``None`` used to write a word-join into a
column named 摘要 and report ``ok: true``.

The caller owns resolution (a file, a node result, a stored dataset) and what to do with the
result; this module owns what the steps are allowed to be.
"""

from __future__ import annotations

import pandas as pd

from services.analysis.pipeline import LLM_OPS, DataAnalysisService


class StepsNotObjectsError(ValueError):
    """The ``steps`` field is not a list of objects (the shape a pipeline can walk)."""


class StepsNeedWorkflowError(ValueError):
    """At least one step needs a model and a run context that this door does not have."""

    def __init__(self, ops):
        self.ops = tuple(str(op) for op in ops)
        super().__init__('these steps need a workflow: ' + ', '.join(self.ops))


def run_steps(df: pd.DataFrame, steps) -> tuple[pd.DataFrame, list]:
    """Apply *steps* to *df*; a named refusal is raised, never a silent degradation."""
    if not isinstance(steps, list) or any(not isinstance(step, dict) for step in steps):
        raise StepsNotObjectsError('steps must be a list of objects')
    model_steps = [str(step.get('op')) for step in steps if step.get('op') in LLM_OPS]
    if model_steps:
        raise StepsNeedWorkflowError(model_steps)
    return DataAnalysisService.run_pipeline(df, steps)
