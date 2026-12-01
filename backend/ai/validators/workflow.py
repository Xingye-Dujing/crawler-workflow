"""The workflow-draft validator: structure plus the engine's own run validation.

A thin adapter over ``workflow_draft.validate``. Its ``{ok, structural, engine}`` report is the
AI surface's published shape — the ``workflow_validate`` tool and ``POST /api/ai/ws/workflow/validate``
both answer with it — so the validator carries it through unchanged instead of redefining a second
contract. The browser's run gate (``POST /api/workflow/validate``) is not this shape: it asks the
same engine for its per-node entries.
"""

from ai import workflow_draft
from ai.validators.base import Validation, Validator, register
from i18n import t


def _check(payload: dict) -> Validation:
    report = workflow_draft.validate(payload)
    problems = (report['structural'] + report['engine'])[:8]
    if report['ok']:
        return Validation(ok=True, report=report)
    return Validation(
        ok=False,
        problems=problems,
        message=t('ai.workflowDraftInvalid', detail='; '.join(problems)),
        report=report,
    )


register(Validator('workflow_draft', _check))
#: ``workflow`` is the kind older harnesses and artifact-apply callers still send.
register(Validator('workflow', _check))
