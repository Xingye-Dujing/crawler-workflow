"""Focus is never painted; the batch strip and the new-conversation alias behave like the page.

The 404 came from a path the server never registered, and the row alias came from nobody ever
writing `title` — both are client-side facts that a browser console shows but a Python test can
still pin at the single place that owns each request.
"""

import re
from pathlib import Path

from static_assets import JS_DIR, css_text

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
    source = (JS_DIR / 'ai' / 'kernel' / 'http.js').read_text(encoding='utf-8')
    assert "'/usage?conversation_id='" in source
    assert "'/conversations/' + encodeURIComponent(this._conversationId) + '/usage'" not in source


def test_a_stale_saved_model_falls_back_to_the_catalogue():
    source = (JS_DIR / 'ai' / 'settings.js').read_text(encoding='utf-8')
    assert 'models.some((item) => item.id === chosen)' in source
    assert 'return models.length ? models[0].id : chosen;' in source


def test_the_export_arrow_has_no_button_border():
    body = _rule('.exports-tree-toggle')
    assert 'border: 0' in body
    assert 'background: transparent' in body


def test_an_empty_failed_turn_says_why_instead_of_showing_a_blank_card():
    source = (JS_DIR / 'ai' / 'features' / 'chat.js').read_text(encoding='utf-8')
    assert "I18n.t('ai.emptyAnswer')" in source
    assert "turn.status === 'error' || turn.status === 'interrupted'" in source


def test_a_new_chat_gets_a_readable_alias():
    composer = (JS_DIR / 'ai' / 'features' / 'composer.js').read_text(encoding='utf-8')
    stream = (JS_DIR / 'ai' / 'kernel' / 'sse.js').read_text(encoding='utf-8')
    assert '_titleFromFirstTurn' in composer
    assert '{ title: alias }' in composer
    assert 'this._titleFromFirstTurn(this._pendingTurnText' in stream
