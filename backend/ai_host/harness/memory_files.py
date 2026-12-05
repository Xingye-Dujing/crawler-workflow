"""The account's memories as the file Deep Agents' MemoryMiddleware reads.

The store is the source of truth; this module projects it into the harness root (the same way
skills are synced) so one file feeds the engine's standard memory contract. The file is written only
when its bytes change, and a write to it is denied to the agent: a memory is applied by the user's
artifact card, never edited behind the store's back.
"""

from __future__ import annotations

from pathlib import Path

#: A prompt hint, not a document. The store already caps each memory; this caps their sum.
MAX_MEMORY_CHARS = 6000


def render(rows: list[dict]) -> str:
    lines = []
    used = 0
    for row in rows or ():
        text = str((row or {}).get('text') or '').strip()
        if not text:
            continue
        line = f'- {text}'
        if used + len(line) + 1 > MAX_MEMORY_CHARS:
            break
        lines.append(line)
        used += len(line) + 1
    if not lines:
        return ''
    return '# Long-term memory\n\n' + '\n'.join(lines) + '\n'


def sync(root: Path, rows: list[dict]) -> str:
    """Write ``memory.md`` when it changed; return its virtual path (``''`` when there is none)."""
    path = Path(root) / 'memory.md'
    text = render(rows)
    if not text:
        if path.exists():
            path.unlink()
        return ''
    if not path.exists() or path.read_text(encoding='utf-8') != text:
        path.write_text(text, encoding='utf-8')
    return './memory.md'
