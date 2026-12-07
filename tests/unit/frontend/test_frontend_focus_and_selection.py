"""Focus is never painted; the batch strip and the new-conversation alias behave like the page.

The 404 came from a path the server never registered, and the row alias came from nobody ever
writing `title` — both are client-side facts that a browser console shows but a Python test can
still pin at the single place that owns each request.
"""

import re
from pathlib import Path

from static_assets import css_text

ROOT = Path(__file__).resolve().parents[3]


def _rule(selector: str) -> str:
    match = re.search(re.escape(selector) + r'\s*\{([^}]*)\}', css_text())
    assert match, f'no CSS rule for {selector}'
    return ' '.join(match.group(1).split())


def test_no_control_paints_a_focus_state():
    sheet = re.sub(r'/\*.*?\*/', '', css_text(), flags=re.S)
    rules = []
    for match in re.finditer(r'([^{}]+)\{([^{}]*)\}', sheet):
        selector = ' '.join(match.group(1).split())
        if ':focus' in selector:
            rules.append((selector, ' '.join(match.group(2).split())))
    # The only remaining focus rule is the one that suppresses the UA halo on every element;
    # no class/id/tag may add a ring, border, shadow or background on focus.
    assert all(selector == '*:focus, *:focus-visible' for selector, _ in rules), rules
    assert all(body.rstrip(';') == 'outline: none' for _, body in rules), rules


def test_the_batch_checkbox_is_small_and_centred_on_the_text():
    body = _rule('.batch-check')
    assert 'width: 11px' in body
    assert 'height: 11px' in body
    assert 'margin: 0 0 0 6px' in body, 'no gap between the label and the box'
    assert 'vertical-align: middle' in body, 'the box is not aligned with the text centre'
    assert 'display: inline-flex' in _rule('.batch-bar')


def test_usage_asks_the_registered_query_route():
    source = (ROOT / 'ai_ui' / 'src' / 'Settings.tsx').read_text(encoding='utf-8')
    assert '/usage?conversation_id=' in source


def test_a_stale_saved_model_falls_back_to_the_catalogue():
    source = (ROOT / 'ai_ui' / 'src' / 'prefs.ts').read_text(encoding='utf-8')
    assert 'models.some((row) => row.id === stored)' in source
    assert 'return models?.[0]?.id || stored ||' in source


def test_the_export_arrow_has_no_button_border():
    body = _rule('.exports-tree-toggle')
    assert 'border: 0' in body
    assert 'background: transparent' in body


def test_an_empty_failed_turn_says_why_instead_of_showing_a_blank_card():
    model = (ROOT / 'ai_ui' / 'src' / 'model.ts').read_text(encoding='utf-8')
    assert "reason: 'error'" in model
    assert 'error: item.error ||' in model
    assert "rawStatus === 'interrupted' ? 'interrupted'" in model, 'a settled turn is not running'
    app = (ROOT / 'ai_ui' / 'src' / 'shell' / 'PanelShell.tsx').read_text(encoding='utf-8')
    assert '{session.error ?' in app, 'a stream failure is printed above the transcript'


def test_a_reattached_stream_that_ends_without_a_terminal_event_is_interrupted():
    """The conversation reattaches to a turn the server settled (its driver died): the stream ends
    with no done/paused/error, and leaving the item running showed 助手正在处理 forever."""
    source = (ROOT / 'ai_ui' / 'src' / 'useAiSession.ts').read_text(encoding='utf-8')
    assert 'await streamGet(path, applyStream(id), controller.signal)' in source
    assert 'patchAssistant(id, cutStream)' in source, 'a stream that ended silently is interrupted'


def test_a_new_chat_gets_a_readable_alias():
    """The alias is now the server's: `/conversations` repairs an id-only title on read."""
    source = (ROOT / 'backend' / 'ai_host' / 'conversation_view.py').read_text(encoding='utf-8')
    assert 'def repair_conversation_title' in source
    assert "title.startswith('conv_')" in source
    assert "alias = ' '.join(texts).strip()[:28]" in source
