"""The turn's content as ACP prompt blocks.

The product already hands a turn text plus attachments (``{'name', 'text', 'image'}`` from the
upload path, or a LangChain image part). ACP wants its own block list, and it tells the runtime
whether it can take an image in this session — both runtimes declare it, but the mapping keeps the
decision explicit rather than sending a block the agent would ignore.
"""

from __future__ import annotations

import mimetypes


def _image(name: str, value: str) -> dict:
    text = str(value or '')
    if text.startswith('data:'):
        head, _, data = text.partition(',')
        mime = head[5:].split(';', 1)[0] or 'image/png'
        return {'type': 'image', 'data': data, 'mimeType': mime}
    mime = mimetypes.guess_type(str(name or ''))[0] or 'image/png'
    return {'type': 'image', 'data': text, 'mimeType': mime}


def _image_url(part: dict) -> dict | None:
    url = part.get('image_url')
    if isinstance(url, dict):
        url = url.get('url')
    if not isinstance(url, str) or not url:
        return None
    if url.startswith('data:'):
        return _image('', url)
    return None


def blocks(content) -> list:
    """One message's content as ACP prompt blocks; unknown parts are dropped, never guessed."""
    if isinstance(content, str):
        return [{'type': 'text', 'text': content}] if content.strip() else []
    if not isinstance(content, list):
        return []
    out: list[dict] = []
    for part in content:
        if isinstance(part, str):
            if part.strip():
                out.append({'type': 'text', 'text': part})
            continue
        if not isinstance(part, dict):
            continue
        kind = str(part.get('type') or '')
        if kind in ('text', 'input_text', 'output_text'):
            text = str(part.get('text') or '')
            if text.strip():
                out.append({'type': 'text', 'text': text})
            continue
        if kind == 'image_url':
            image = _image_url(part)
            if image is not None:
                out.append(image)
            continue
        if kind == 'image' and part.get('data'):
            out.append(
                {
                    'type': 'image',
                    'data': str(part.get('data')),
                    'mimeType': str(part.get('mimeType') or 'image/png'),
                }
            )
            continue
        if part.get('image'):
            out.append(_image(str(part.get('name') or ''), str(part['image'])))
            continue
        if part.get('text'):
            name = str(part.get('name') or '').strip()
            body = str(part['text'])
            out.append({'type': 'text', 'text': f'## {name}\n{body}' if name else body})
    return out
