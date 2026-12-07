"""Host attachments in the two shapes a turn needs.

The browser uploads bytes and the host extracts them once (``ai_host.wire.attachments``): a text
attachment carries the extracted words, an image carries a data URL. The model needs content parts
(``text`` / ``image_url``), while the transcript only needs the file's identity — persisting the
extracted bytes both bloated every conversation read and was never rendered by the panel.
"""

from __future__ import annotations


def message_parts(rows) -> list[dict]:
    """The attachment rows as LangChain/OpenAI content parts for this turn."""
    parts: list[dict] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        if row.get('type'):
            # A caller that already built a content part (the legacy one-prompt shape) keeps it.
            parts.append(row)
            continue
        name = str(row.get('name') or '')
        text = str(row.get('text') or '')
        image = str(row.get('image') or '')
        if text:
            label = f'附件 {name}' if name else '附件'
            parts.append({'type': 'text', 'text': f'{label}：\n\n{text}'})
        if image:
            parts.append({'type': 'image_url', 'image_url': {'url': image}})
    return parts


def transcript_blocks(rows) -> list[dict]:
    """The attachment rows as the transcript's own small blocks: a name and the stored file id."""
    blocks: list[dict] = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        name = str(row.get('name') or '')
        file_id = str(row.get('file_id') or '')
        if name or file_id:
            blocks.append({'name': name, 'file_id': file_id})
    return blocks
