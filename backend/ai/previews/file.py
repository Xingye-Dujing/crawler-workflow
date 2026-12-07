"""File-artifact preview: the name and type of the document the user is being asked to open."""

from ai.previews.base import Preview, PreviewItem, register
from i18n import t


def _preview(payload: dict, _current: dict | None = None) -> Preview:
    name = str(payload.get('name') or payload.get('title') or '').strip()
    mime = str(payload.get('mime') or '').strip()
    return Preview(
        kind='file',
        title=t('ai.preview.title'),
        summary=t('ai.preview.file', name=name or mime or 'file'),
        items=[PreviewItem(id='file', label=name or mime or 'file', detail=mime, action='info')],
    )


register('file', _preview)
