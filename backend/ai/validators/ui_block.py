"""The ``ui_block`` validator: a declarative block tree must be drawable by the panel.

The tree is checked against ``ai.ui_blocks`` — the same catalogue the prompt teaches and the
preview describes. A refusal names the path and the reason so the model can repair its own draft in
the same turn, instead of the card rendering a blank box.
"""

from ai import ui_blocks
from ai.validators.base import Validation, Validator, register
from i18n import t


def _check(payload: dict) -> Validation:
    block = payload.get('block') if isinstance(payload, dict) else None
    problems = ui_blocks.block_problems(block)
    if problems:
        return Validation(
            ok=False,
            problems=problems,
            message=t('ai.uiBlockInvalid', detail='; '.join(problems[:3])),
        )
    return Validation(ok=True, payload={'block': block})


register(Validator('ui_block', _check))
