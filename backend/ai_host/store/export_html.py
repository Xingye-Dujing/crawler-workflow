"""The static HTML export of one conversation: one self-contained page.

Split out of ``ai_host.store.transcript`` when that module crossed its size budget. It is pure
rendering: it reads a stored conversation and its messages and returns a string with no script,
no request and no external asset. The look is the product's own OMM-ZEN vocabulary copied into the
page, because a file that must open offline cannot read the app's stylesheet.
"""

from __future__ import annotations

import html
from datetime import datetime

from ai.ui_blocks import render_html
from markdown_it import MarkdownIt

from ._compat import utc_now

#: A conversation's text blocks are Markdown (the panel draws them that way). ``html=False`` is the
#: security half: model-written HTML stays text on the page, exactly as the export always promised.
_MARKDOWN = MarkdownIt('commonmark', {'html': False, 'breaks': True}).enable('table').enable('strikethrough')

_EXPORT_CSS = """
:root {
  color-scheme: light dark;
  --bg: #fff;
  --paper: #fff;
  --text: #1a1a1a;
  --text-dim: rgba(26, 26, 26, .4);
  --text-faint: rgba(26, 26, 26, .15);
  --ink: #1a1a1a;
  --line: rgba(26, 26, 26, .15);
  --line2: rgba(26, 26, 26, .06);
  --hover: rgba(26, 26, 26, .06);
  --tone-info: #4a6fa5;
  --tone-success: #4e8061;
  --tone-warning: #9a7740;
  --tone-error: #a85454;
  --radius: 2px;
  --font: "Literata", "Georgia", "Times New Roman", "Songti SC", "SimSun", "宋体", serif;
  --mono: "Cascadia Mono", "SFMono-Regular", Consolas, "Liberation Mono", monospace;
  --measure: 46rem;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #14161b;
    --paper: #1c2027;
    --text: #e7e5df;
    --text-dim: rgba(231, 229, 223, .52);
    --text-faint: rgba(231, 229, 223, .22);
    --ink: #e7e5df;
    --line: rgba(231, 229, 223, .18);
    --line2: rgba(231, 229, 223, .08);
    --hover: rgba(231, 229, 223, .08);
    --tone-info: #7d9cc9;
    --tone-success: #6aa884;
    --tone-warning: #c79a5b;
    --tone-error: #cf7a7a;
  }
}
*, *::before, *::after { margin: 0; padding: 0; box-sizing: border-box; border-radius: var(--radius); }
html { -webkit-text-size-adjust: 100%; }
body {
  background: var(--bg);
  color: var(--text);
  font-family: var(--font);
  font-size: 13.5px;
  line-height: 1.72;
  padding: clamp(2rem, 6vw, 4rem) 1.25rem 5rem;
  -webkit-font-smoothing: antialiased;
}
::selection { background: var(--hover); }
.page { max-width: var(--measure); margin: 0 auto; }

.masthead { border-bottom: 1px solid var(--ink); padding-bottom: 1.35rem; margin-bottom: 2.4rem; }
.eyebrow { display: flex; align-items: center; gap: .55rem; color: var(--text-dim);
  font-size: 10px; letter-spacing: 2.2px; text-transform: uppercase; }
.eyebrow::before { content: ''; width: 9px; height: 9px; background: var(--ink); }
.masthead h1 { margin: .95rem 0 .55rem; font-size: clamp(1.35rem, 4vw, 1.7rem); font-weight: 500;
  letter-spacing: .015em; line-height: 1.4; overflow-wrap: anywhere; }
.meta { display: flex; flex-wrap: wrap; gap: .3rem .9rem; color: var(--text-dim);
  font-size: 10.5px; letter-spacing: .06em; font-variant-numeric: tabular-nums; }
.meta span + span::before { content: '·'; margin-inline-end: .9rem; color: var(--text-faint); }

.turn { border-top: 1px solid var(--line); padding: 1.7rem 0 2rem; break-inside: avoid-page; }
.turn:first-of-type { border-top: 0; padding-top: .2rem; }
.who { display: flex; align-items: baseline; gap: .7rem; margin-bottom: .8rem; }
.speaker { font-size: 10px; font-weight: 500; letter-spacing: 1.9px; text-transform: uppercase; }
.turn-assistant .speaker { color: var(--text); }
.turn-user .speaker, .turn-other .speaker { color: var(--text-dim); }
.turn-assistant .speaker::before { content: ''; display: inline-block; width: 6px; height: 6px;
  margin-inline-end: .55rem; background: var(--ink); vertical-align: .08em; }
.when { color: var(--text-dim); font-size: 10px; letter-spacing: .04em; font-variant-numeric: tabular-nums; }
.body { display: flex; min-width: 0; flex-direction: column; gap: .8rem; }
.body p { white-space: pre-wrap; overflow-wrap: anywhere; }
.turn-user .body { background: var(--hover); padding: .7rem .95rem; }
.body :is(h1, h2, h3, h4, h5, h6) { margin: 1.3rem 0 .5rem; font-weight: 500; line-height: 1.4; }
.body h1 { font-size: 1.35rem; }
.body h2 { font-size: 1.18rem; }
.body h3 { font-size: 1.05rem; }
.body ul, .body ol { padding-inline-start: 1.3rem; }
.body li { margin: .18rem 0; }
.body blockquote { border-inline-start: 2px solid var(--line); padding-inline-start: .8rem;
  color: var(--text-dim); }
.body code { padding: .05rem .3rem; background: var(--line2); font-family: var(--mono); font-size: .92em; }
.body pre { padding: .7rem .9rem; background: var(--line2); overflow-x: auto; }
.body pre code { padding: 0; background: none; font-size: 11.5px; line-height: 1.6; }
.body a { color: var(--text); text-decoration: underline; text-underline-offset: .18em; }
.body hr { margin: 1.4rem 0; border: 0; border-top: 1px solid var(--line); }
.body > table { width: 100%; margin: .4rem 0; border-collapse: collapse; font-size: 11.5px; }
.body > table th, .body > table td { border-bottom: 1px solid var(--line2); padding: .35rem .5rem;
  text-align: start; vertical-align: top; }
.body > table th { color: var(--text-dim); font-size: 10px; font-weight: 500; letter-spacing: .06em;
  text-transform: uppercase; }
.body img { max-width: 100%; }

.trace { border-inline-start: 1px solid var(--line); padding-inline-start: .85rem; }
.trace-label { margin-bottom: .35rem; color: var(--text-faint); font-family: var(--mono);
  font-size: 9.5px; letter-spacing: .12em; text-transform: uppercase; }
.trace-list { list-style: none; color: var(--text-dim); font-family: var(--mono);
  font-size: 10.5px; line-height: 1.75; }
.trace-list li { overflow-wrap: anywhere; }
.trace-list li::before { content: '—'; margin-inline-end: .5rem; color: var(--text-faint); }

.chips { display: flex; flex-wrap: wrap; gap: .4rem; }
.chip { display: inline-flex; align-items: center; gap: .45rem; border: 1px solid var(--line);
  padding: .12rem .5rem; color: var(--text-dim); font-family: var(--mono); font-size: 10.5px; }
.chip::before { content: ''; width: 5px; height: 5px; background: var(--text-faint); }

.plan { display: flex; flex-direction: column; gap: .35rem; list-style: none;
  border-inline-start: 1px solid var(--line); padding-inline-start: .9rem; }
.plan li { font-size: 12px; }
.step-state { margin-inline-end: .55rem; color: var(--text-dim); font-family: var(--mono);
  font-size: 9.5px; letter-spacing: .08em; text-transform: uppercase; }

.error { border: 1px solid var(--tone-error); border-inline-start-width: 3px; color: var(--tone-error);
  padding: .65rem .85rem; font-size: 12px; white-space: pre-wrap; overflow-wrap: anywhere; }

.blk-stack { display: flex; flex-direction: column; gap: .6rem; }
.blk-row { display: flex; flex-wrap: wrap; gap: .6rem; }
.blk-row > * { flex: 1 1 12rem; min-width: 0; }
.blk-card { display: flex; flex-direction: column; gap: .5rem; border: 1px solid var(--line);
  padding: .75rem .9rem; }
.blk-title { font-size: 12.5px; font-weight: 500; }
.blk-text { font-size: 12.5px; line-height: 1.65; }
.blk-divider { border: 0; border-top: 1px solid var(--line2); margin: .2rem 0; }
.blk-callout { display: flex; flex-direction: column; gap: .25rem; padding-inline-start: .75rem;
  border-inline-start: 2px solid var(--tone, var(--text-dim)); }
.blk-badge { display: inline-block; border: 1px solid var(--tone, var(--line)); color: var(--tone, var(--text-dim));
  padding: .05rem .5rem; font-family: var(--mono); font-size: 9.5px; letter-spacing: .08em;
  text-transform: uppercase; }
.blk-stat { display: flex; flex-direction: column; gap: .1rem; }
.blk-stat .blk-value { color: var(--tone, inherit); font-size: 1.15rem; font-weight: 500;
  font-variant-numeric: tabular-nums; }
.blk-label, .blk-delta { color: var(--text-dim); font-size: 10.5px; letter-spacing: .04em; }
.blk-kv { display: grid; grid-template-columns: max-content 1fr; gap: .15rem .9rem; font-size: 12px; }
.blk-kv dt { color: var(--text-dim); }
.blk-kv dd { margin: 0; }
.blk-table-wrap { overflow-x: auto; }
.blk-table { width: 100%; border-collapse: collapse; font-size: 11.5px; }
.blk-table th, .blk-table td { border-bottom: 1px solid var(--line2); padding: .35rem .5rem;
  text-align: start; vertical-align: top; }
.blk-table th { color: var(--text-dim); font-size: 10px; font-weight: 500; letter-spacing: .06em;
  text-transform: uppercase; }
.blk-progress { display: flex; flex-direction: column; gap: .3rem; }
.blk-progress progress { width: 100%; height: .35rem; accent-color: var(--ink); }
.blk-tone-info { --tone: var(--tone-info); }
.blk-tone-success { --tone: var(--tone-success); }
.blk-tone-warning { --tone: var(--tone-warning); }
.blk-tone-error { --tone: var(--tone-error); }

.footer { display: flex; flex-wrap: wrap; justify-content: space-between; gap: .5rem 1rem;
  margin-top: 3rem; border-top: 1px solid var(--line); padding-top: 1.1rem;
  color: var(--text-faint); font-size: 9.5px; letter-spacing: .12em; text-transform: uppercase; }

@media (max-width: 34rem) {
  body { padding: 1.75rem 1rem 3rem; }
  .turn-user .body { padding: .6rem .75rem; }
}
@media print {
  :root { color-scheme: light; --bg: #fff; --paper: #fff; --text: #1a1a1a;
    --text-dim: rgba(26, 26, 26, .55); --text-faint: rgba(26, 26, 26, .25); --ink: #1a1a1a;
    --line: rgba(26, 26, 26, .2); --line2: rgba(26, 26, 26, .08); --hover: rgba(26, 26, 26, .05); }
  body { padding: 0; font-size: 11pt; }
  .turn { break-inside: avoid-page; }
  .body pre { white-space: pre-wrap; }
}
""".strip()


def _html_text(text) -> str:
    """Escape one text block and keep its own line breaks, which are part of what the model wrote."""
    return html.escape(str(text or '')).replace('\n', '<br>')


def _ui_block_node(block: dict):
    """The ``ui_block`` tree a stored ``present_artifact`` call proposed, or ``None``.

    The transcript stores the call's proposal, not the artifact row: the durable object lives in
    ``artifacts`` and carries the same payload the panel drew while the turn ran.
    """
    if str(block.get('type') or '') != 'tool_use' or str(block.get('name') or '') != 'present_artifact':
        return None
    call = block.get('input') if isinstance(block.get('input'), dict) else {}
    if str(call.get('kind') or '') != 'ui_block':
        return None
    payload = call.get('payload') if isinstance(call.get('payload'), dict) else {}
    return payload.get('block') if isinstance(payload.get('block'), dict) else None


def _html_when(value) -> str:
    """One stored timestamp on the reader's own clock, never a raw ISO string."""
    text = str(value or '')
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        return text
    if moment.tzinfo is not None:
        moment = moment.astimezone()
    return moment.strftime('%Y-%m-%d %H:%M')


def _trace_item(kind: str, name: str = '') -> str:
    return f'<li>{html.escape(f"{kind} · {name}" if name else kind)}</li>'


def _html_plan(block: dict) -> str:
    steps = block.get('steps') if isinstance(block.get('steps'), list) else []
    rows = []
    for step in steps:
        if not isinstance(step, dict):
            continue
        state = str(step.get('status') or '')
        badge = f'<span class="step-state">{html.escape(state)}</span>' if state else ''
        rows.append(f'<li>{badge}{html.escape(str(step.get("title") or ""))}</li>')
    return f'<ol class="plan">{"".join(rows)}</ol>' if rows else ''


def _flush_parts(body: list[str], trace: list[str], chips: list[str]) -> None:
    """Close one run of process rows or attachment chips into its own block."""
    if trace:
        from i18n import t

        label = html.escape(t('ai.exportTrace', n=len(trace)))
        body.append(
            '<div class="trace">'
            f'<div class="trace-label">{label}</div>'
            f'<ol class="trace-list">{"".join(trace)}</ol>'
            '</div>'
        )
        trace.clear()
    if chips:
        body.append(f'<div class="chips">{"".join(chips)}</div>')
        chips.clear()


def export_page(conv: dict, messages: list[dict]) -> str:
    """One self-contained page: no script, no request, no asset.

    It is what the reader keeps after the conversation is deleted or the workspace moves, so it
    carries the text verbatim, draws a ``ui_block`` tree as the table or card it was, and keeps the
    model's process in a quiet trace instead of one paragraph per call.
    """
    title = str(conv.get('title') or 'Conversation')
    from i18n import get_lang, t

    lang = 'en' if get_lang() == 'en' else 'zh'
    speakers = {'user': t('ai.exportYou'), 'assistant': t('ai.exportAssistant')}
    meta = (
        f'<span>{html.escape(_html_when(conv.get("created_at")))}</span>'
        f'<span>{html.escape(t("ai.exportMessages", n=len(messages)))}</span>'
        f'<span>{html.escape(t("ai.exportGenerated", when=_html_when(utc_now())))}</span>'
    )
    sections = []
    for message in messages:
        role = str(message.get('role') or '')
        speaker = speakers.get(role) or role or t('ai.exportMessage')
        partition = role if role in ('user', 'assistant') else 'other'
        body: list[str] = []
        trace: list[str] = []
        chips: list[str] = []

        for block in message.get('blocks') or ():
            kind = str(block.get('type') or '')
            name = str(block.get('name') or '')
            if kind == 'text':
                _flush_parts(body, trace, chips)
                body.append(_MARKDOWN.render(str(block.get('text') or '')))
                continue
            if not kind and name:
                chips.append(f'<span class="chip">{html.escape(name)}</span>')
                continue
            node = _ui_block_node(block)
            drawn = render_html(node) if node is not None else ''
            if drawn:
                _flush_parts(body, trace, chips)
                body.append(drawn)
                continue
            if kind == 'tool_result':
                # A successful result is the tool card's content in the panel; only a failure is
                # a fact the reader still needs after the card is gone.
                if block.get('is_error'):
                    _flush_parts(body, trace, chips)
                    body.append(f'<div class="error">{_html_text(block.get("content"))}</div>')
                continue
            if kind == 'error':
                _flush_parts(body, trace, chips)
                body.append(f'<div class="error">{_html_text(block.get("text"))}</div>')
                continue
            if kind == 'plan':
                plan = _html_plan(block)
                _flush_parts(body, trace, chips)
                body.append(plan or _trace_item(kind))
                continue
            if kind == 'note':
                trace.append(_trace_item(kind, str(block.get('text') or '')))
                continue
            if kind:
                trace.append(_trace_item(kind, name))
        _flush_parts(body, trace, chips)
        created = str(message.get('created_at') or '')
        sections.append(
            f'<section class="turn turn-{partition}" data-role="{html.escape(role)}">'
            '<div class="who">'
            f'<span class="speaker">{html.escape(speaker)}</span>'
            f'<time class="when" datetime="{html.escape(created)}">{html.escape(_html_when(created))}</time>'
            '</div>'
            f'<div class="body">{"".join(body)}</div>'
            '</section>'
        )
    return (
        f'<!doctype html>\n<html lang="{lang}">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f'<title>{html.escape(title)}</title>\n<style>\n{_EXPORT_CSS}\n</style>\n</head>\n<body>\n'
        '<main class="page">\n<header class="masthead">\n'
        f'<p class="eyebrow">{html.escape(t("ai.exportEyebrow"))}</p>\n'
        f'<h1>{html.escape(title)}</h1>\n'
        f'<p class="meta">{meta}</p>\n</header>\n'
        f'{"".join(sections)}\n'
        f'<footer class="footer"><span>{html.escape(t("ai.exportFooter"))}</span></footer>\n'
        '</main>\n</body>\n</html>\n'
    )
