"""The ``ui_block`` preview: what the reader will see, by component.

A block applies nothing, so its preview is a shape report rather than a change list: the summary
says how many blocks arrive and the items name each component once with its count. That is enough
for the card to be legible before it draws, and it keeps the same contract as every other kind.
"""

from ai import ui_blocks
from ai.previews.base import Preview, PreviewItem, register
from i18n import t


def _preview(payload: dict, _current: dict | None = None) -> Preview:
    block = payload.get('block') if isinstance(payload, dict) else None
    used = ui_blocks.types_used(block)
    items = [
        PreviewItem(
            id=name,
            label=f'{name} ×{count}',
            detail=t('ai.preview.uiBlockItem'),
            action='info',
            selectable=False,
        )
        for name, count in used.items()
    ]
    return Preview(
        kind='ui_block',
        title=t('ai.preview.uiBlockTitle'),
        summary=t('ai.preview.uiBlockSummary', n=ui_blocks.count_nodes(block)),
        items=items,
    )


register('ui_block', _preview)
