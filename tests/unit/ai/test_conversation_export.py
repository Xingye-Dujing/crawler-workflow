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
    assert '第一行<br' in page, "the writer's own line break survives"


def test_markdown_becomes_markup_but_raw_html_never_does(tmp_path):
    store = Store(str(tmp_path / 'ai.db'))
    conversation = store.create_conversation('default', title='format')
    turn = store.create_turn('turn-1', conversation['id'], 'default')
    store.append_message(
        conversation['id'],
        turn['id'],
        'assistant',
        [
            {
                'type': 'text',
                'text': '# 标题\n\n**要点**\n\n| 组 | 均值 |\n|---|---|\n| A | 1.2 |\n\n<img src=x onerror=alert(1)>',
            }
        ],
    )

    page = store.export_conversation(conversation['id'], 'default', 'html')

    assert '<h1>标题</h1>' in page
    assert '<strong>要点</strong>' in page
    assert '<table>' in page and '<th>组</th>' in page and '<td>1.2</td>' in page
    assert '<img' not in page, 'model-written HTML is text, never markup'
    assert '&lt;img src=x onerror=alert(1)&gt;' in page


def test_a_non_text_block_is_named_not_rendered(tmp_path):
    store, conversation = _conversation(tmp_path)

    page = store.export_conversation(conversation, 'default', 'html')

    assert 'tool_use · dataset_peek' in page
    assert t('ai.exportMessages', n=2) in page


def test_the_page_reads_as_the_product_itself(tmp_path):
    store, conversation = _conversation(tmp_path)

    page = store.export_conversation(conversation, 'default', 'html')

    assert '<main class="page">' in page and '<header class="masthead">' in page
    assert '--font: "Literata"' in page and '--radius: 2px' in page, 'the OMM-ZEN tokens travel with the file'
    assert '<section class="turn turn-user" data-role="user">' in page
    assert '<time class="when" datetime="' in page, 'a turn is stamped, not labelled with a raw ISO string'
    assert '<div class="trace">' in page, 'thinking and tool calls are one quiet trace, not paragraphs'
    assert '<footer class="footer">' in page


def test_attachments_and_tool_results_keep_their_meaning(tmp_path):
    store = Store(str(tmp_path / 'ai.db'))
    conversation = store.create_conversation('default', title='附件')
    turn = store.create_turn('turn-1', conversation['id'], 'default')
    store.append_message(
        conversation['id'],
        turn['id'],
        'user',
        [
            {'type': 'text', 'text': '看这份文件'},
            {'name': 'notes.md', 'text': '', 'image': '', 'file_id': 'file_1'},
        ],
    )
    store.append_message(
        conversation['id'],
        turn['id'],
        'assistant',
        [
            {'type': 'thinking', 'text': '先读文件'},
            {'type': 'tool_use', 'name': 'read_file', 'input': {'file_path': 'notes.md'}},
            {'type': 'tool_result', 'content': '...'},
            {'type': 'tool_use', 'name': 'dataset_page', 'input': {}},
            {'type': 'tool_result', 'content': 'dataset not found', 'is_error': True},
            {'type': 'text', 'text': '读完了'},
        ],
    )

    page = store.export_conversation(conversation['id'], 'default', 'html')

    assert '<span class="chip">notes.md</span>' in page, 'the sent file stays visible after the app is gone'
    assert 'tool_use · read_file' in page
    assert 'tool_result' not in page, 'a successful result is the tool card content, not a step'
    assert '<div class="error">dataset not found</div>' in page, 'a failed call stays a visible failure'
    assert '读完了' in page


def test_markdown_and_json_stay_what_they_were(tmp_path):
    store, conversation = _conversation(tmp_path)

    markdown = store.export_conversation(conversation, 'default', 'md')
    payload = store.export_conversation(conversation, 'default', 'json')

    assert markdown.startswith('# 关于')
    assert '"messages"' in payload
