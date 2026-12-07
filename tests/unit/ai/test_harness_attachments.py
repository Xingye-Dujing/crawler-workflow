"""Host attachments: content parts for the model, identity only for the transcript.

The browser uploads bytes; the host extracts them once. The model must receive standard content
parts (a strict gateway rejects anything else), and the stored message must not carry the document
text or a base64 image — the panel never renders either, and every conversation read shipped it back.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


def test_a_text_attachment_becomes_a_text_part_with_its_name():
    from ai_host.harness.attachments import message_parts

    parts = message_parts([{'name': 'notes.md', 'text': '正文', 'image': '', 'file_id': 'f1'}])
    assert parts == [{'type': 'text', 'text': '附件 notes.md：\n\n正文'}]


def test_an_image_attachment_becomes_an_image_url_part():
    from ai_host.harness.attachments import message_parts

    url = 'data:image/png;base64,AAAA'
    parts = message_parts([{'name': 'shot.png', 'text': '', 'image': url, 'file_id': 'f2'}])
    assert parts == [{'type': 'image_url', 'image_url': {'url': url}}]


def test_a_part_built_by_the_caller_is_not_rewrapped():
    from ai_host.harness.attachments import message_parts

    part = {'type': 'text', 'text': '附件'}
    assert message_parts([part]) == [part]


def test_the_transcript_keeps_only_the_name_and_file_id():
    from ai_host.harness.attachments import transcript_blocks

    rows = [{'name': 'notes.md', 'text': '很长的正文', 'image': 'data:image/png;base64,AAAA', 'file_id': 'f1'}]
    assert transcript_blocks(rows) == [{'name': 'notes.md', 'file_id': 'f1'}]
