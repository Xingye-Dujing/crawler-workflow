"""The AI panel's motion is one small vocabulary, and it is honest.

The four moments (send, wait, stream, settle) live in ``ai_ui/src/styles.css`` as tokens and
named classes. These checks catch the failure a visual review cannot: a class that is used but
never defined (the element simply does not move), a moving class that reduced motion forgot, and
a shimmer utility that was named but never imported.
"""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import pytest
from node_runner import run_node

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[3]
SRC = ROOT / 'ai_ui' / 'src'
HARNESS = ROOT / 'tests' / 'frontend' / 'harness_ai2_motion.mjs'
BUILT = ROOT / 'backend' / 'static' / 'ai2'

MOTION_CLASSES = (
    'aui-enter',
    'aui-enter-soft',
    'aui-fade-in',
    'aui-slide-in',
    'aui-rule',
    'aui-stagger',
    'aui-press',
    'aui-trace',
    'aui-badge',
)


def _css() -> str:
    return (SRC / 'styles.css').read_text(encoding='utf-8')


def _used_motion_classes() -> set[str]:
    text = '\n'.join(path.read_text(encoding='utf-8') for path in sorted(SRC.rglob('*.tsx')))
    return set(
        re.findall(r'\baui-(?:enter-soft|enter|fade-in|slide-in|pop|rule|stagger|press|trace|badge|tab-enter)\b', text)
    )


def test_a_motion_class_is_never_used_before_it_is_defined():
    used = _used_motion_classes()
    assert used, 'the panel lost its motion classes altogether'
    css = _css()
    missing = sorted(name for name in used if f'.{name}' not in css)
    assert missing == [], 'these classes are used in TSX but never defined in styles.css: ' + ', '.join(missing)


def test_every_moving_class_is_turned_off_by_reduced_motion():
    css = _css()
    at = css.find('@media (prefers-reduced-motion: reduce)')
    assert at >= 0, 'the motion system has no reduced-motion branch'
    block = css[at:]
    assert 'animation: none !important' in block, 'reduced motion must stop the animations'
    missing = [name for name in MOTION_CLASSES if name not in {'aui-press', 'aui-stagger'} and f'.{name}' not in block]
    assert missing == [], 'reduced motion does not name these moving classes: ' + ', '.join(missing)
    assert '.aui-stagger > *' in block, 'the staggered rows must stop together'
    assert '.aui-trace::after' in block, 'the waiting mark must stop'
    assert "[data-streaming='true']" in block, 'the stream caret must stop'


def test_the_motion_tokens_are_the_panel_s_own():
    css = _css()
    for token in (
        '--motion-spring:',
        '--motion-ease-out:',
        '--motion-dur-micro:',
        '--motion-dur-enter: 240ms',
        '--motion-stagger: 32ms',
    ):
        assert token in css, f'style.css is missing {token}'
    assert 'var(--motion-spring)' in css
    assert 'var(--motion-ease-out)' in css


def test_the_wait_is_one_trace_plus_a_measured_number():
    text = (SRC / 'components/assistant-ui/elements/thinking-indicator.tsx').read_text(encoding='utf-8')
    assert 'role="status"' in text
    assert 'aria-live="polite"' in text
    assert 'aui-trace' in text
    assert 'animate-pulse' not in text, 'a second waiting mark is a different promise'
    assert 'Loader' not in text, 'the wait is not a spinner'
    assert 'Date.now()' in text and 'setInterval' in text, 'the number must be measured'
    assert 'elapsedLabel' in text, 'the display rule belongs in motion.ts, where it is tested'


def test_the_caret_marks_only_the_last_text_part():
    text = (SRC / 'components/assistant-ui/elements/thread.aui.tsx').read_text(encoding='utf-8')
    assert re.search(r'parts\.at\(-1\)\?\.type === "text"', text), (
        'the caret must know the last part is text, not a tool card'
    )
    assert 'data-streaming={streaming || undefined}' in text
    css = _css()
    assert "[data-streaming='true'] > .aui-md:last-child" in css
    assert 'animation: aui-caret' in css


def test_the_shimmer_utility_is_actually_emitted():
    css = _css()
    assert "@import 'tw-shimmer'" in css, 'the shimmer class is a tw-shimmer utility'
    manifest = json.loads((BUILT / 'build.json').read_text(encoding='utf-8'))
    bundle = (BUILT / manifest['style']).read_text(encoding='utf-8')
    assert 'tw-shimmer' in bundle or '--shimmer-track-height' in bundle, (
        'the built stylesheet does not carry the shimmer utility'
    )


@pytest.mark.skipif(shutil.which('node') is None, reason='node not installed')
def test_the_actions_enter_only_when_the_turn_settles():
    text = (SRC / 'components/assistant-ui/elements/thread.aui.tsx').read_text(encoding='utf-8')
    assert 's.message.status?.type === "complete"' in text, 'the action bar must read completion'
    assert 'complete && "aui-enter-soft' in text, 'the settle entrance is added at completion, not at mount'


def test_the_waiting_rule_is_proved_without_a_browser():
    proc = run_node(str(HARNESS))
    assert proc.returncode == 0, proc.stdout[-800:] + proc.stderr[-1200:]
    result = json.loads(proc.stdout)
    assert result['ok'] is True
    assert result['checks'] >= 11
