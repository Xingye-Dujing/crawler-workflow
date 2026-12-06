"""A conversation exported as one static page: it keeps the words and never calls back.

The page is what a reader keeps after the conversation is deleted or the workspace moves, so it
must be self-contained (no script, no asset) and it must not turn model output into markup: a
``<script>`` the model wrote stays text on the page.
"""

import pytest
from ai_host.store import Store

from i18n import t

pytestmark = pytest.mark.unit


def _conversation(tmp_path):
    store = Store(str(tmp_path / 'ai.db'))
    conversation = store.create_conversation('default', title='关于 <统计> 的讨论')
    turn = store.create_turn('turn-1', conversation['id'], 'default')
    store.append_message(
        conversation['id'],
        turn['id'],
        'user',
        [{'type': 'text', 'text': '第一行\n<script>alert(1)</script>'}],
    )
    store.append_message(
        conversation['id'],
        turn['id'],
        'assistant',
        [
            {'type': 'text', 'text': '答案'},
            {'type': 'tool_use', 'name': 'dataset_peek'},
        ],
    )
    return store, conversation['id']


def test_the_page_is_a_complete_document_with_no_script(tmp_path):
    store, conversation = _conversation(tmp_path)

    page = store.export_conversation(conversation, 'default', 'html')

    assert page.startswith('<!doctype html>')
    assert page.rstrip().endswith('</html>')
    assert '<style>' in page and 'http' not in page, 'a static page carries its own look and no request'
    assert '<script>' not in page


def test_model_output_is_text_not_markup(tmp_path):
    store, conversation = _conversation(tmp_path)

    page = store.export_conversation(conversation, 'default', 'html')

    assert '&lt;script&gt;alert(1)&lt;/script&gt;' in page
    assert '&lt;统计&gt;' in page, 'the title is escaped too'
    assert '第一行<br>' in page, "the writer's own line break survives"


def test_a_non_text_block_is_named_not_rendered(tmp_path):
    store, conversation = _conversation(tmp_path)

    page = store.export_conversation(conversation, 'default', 'html')

    assert 'tool_use · dataset_peek' in page
    assert t('ai.exportMessages', n=2) in page


def test_markdown_and_json_stay_what_they_were(tmp_path):
    store, conversation = _conversation(tmp_path)

    markdown = store.export_conversation(conversation, 'default', 'md')
    payload = store.export_conversation(conversation, 'default', 'json')

    assert markdown.startswith('# 关于')
    assert '"messages"' in payload
