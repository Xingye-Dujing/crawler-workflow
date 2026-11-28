"""Panel content wraps; it is never replaced by a “…” the user cannot read or click.

The action strip in the run manager is the regression that started this: `.runs-mgr-ops` said
``white-space: normal``, but the shared `table.data-preview-table td` rule is more specific and
kept clipping every cell — so the last buttons vanished behind “…” no matter what the strip
said. The fix belongs to the shared cell, which is why this test names the content selectors
the page actually paints rather than one panel's workaround.
"""

import re

from static_assets import css_text

# Text the user reads inside a panel: table cells, names, hints, paths, commands, tool args.
CONTENT_SELECTORS = (
    'table.data-preview-table th,\ntable.data-preview-table td',
    '.rm-group-name',
    '.ai-head-title',
    '.ai-ref-row .ai-ref-label',
    '.ai-attachment > span',
    '.ai-monitor-text',
    '.ai-session-group-label',
    '.ai-session-title',
    '.ai-source-title',
    '.ai-context-bar .ai-hint',
    '.ai-folder-path',
    '.ai-folder-name',
    '.ai-tool-args',
    '.ai-session-model',
    '.run-log-title',
    '.layout-baseline-hint',
    '#clipboard-drawer .clip-title',
    '.clip-label',
    '.studio-status',
    '.rin-type',
    '.rin-title',
    '.rps-node-name',
    '.outline-row',
    '.proc-cmd',
)

# Dropdown values and the canvas node box are controls/a drawing surface, not panel prose; their
# single-line cap is a separate contract with its own browser tests.
ELLIPSIS_ALLOWED = {
    '.node-title',
    '.cselect-value',
    '.cselect-option-label',
    '.cselect-option.multi .cselect-option-label',
    '.ai-host',
}


def _body(selector: str) -> str:
    match = re.search(re.escape(selector) + r'\s*\{([^}]*)\}', css_text())
    assert match, f'no CSS rule for {selector}'
    return match.group(1)


def test_every_panel_content_selector_wraps():
    for selector in CONTENT_SELECTORS:
        body = _body(selector)
        assert 'text-overflow: ellipsis' not in body, f'{selector} still hides its tail'
        assert 'white-space: normal' in body or 'overflow-wrap: anywhere' in body, selector


def test_the_action_strip_no_longer_needs_a_specificity_override():
    body = _body('.runs-mgr-ops')
    assert 'white-space' not in body and 'text-overflow' not in body
    # One button's own label must still stay intact; wrapping happens between buttons.
    assert 'white-space: nowrap' in _body('.runs-mgr-ops .runs-mgr-btn')


def test_no_other_workbench_rule_silently_ellipsises_content():
    sheet = re.sub(r'/\*.*?\*/', '', css_text(), flags=re.S)
    found = set()
    for match in re.finditer(r'([^{}]+)\{([^{}]*text-overflow:\s*ellipsis[^{}]*)\}', sheet):
        found.add(' '.join(match.group(1).split()))
    assert found <= ELLIPSIS_ALLOWED, f'unexpected ellipsis rules: {sorted(found - ELLIPSIS_ALLOWED)}'
