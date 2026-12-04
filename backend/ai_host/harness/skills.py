"""SkillSpec -> ``SKILL.md``, the one format the harness can read.

The declaration stays in ``ai/skills.py``; this module only renders it. Two reasons for a generated
file instead of a hand-written one:

* the harness discovers skills from disk, so the product needs a file per skill anyway;
* ``include_tools`` is the same whitelist the skill already declares, and a second hand-maintained
  copy would drift the first time a tool is added.

A file is rewritten only when its bytes change. A rewrite bumps mtime, and the harness caches skill
metadata per thread; touching every file on every start would invalidate that cache for nothing.
"""

from __future__ import annotations

import json
from pathlib import Path


def _scalar(value: str) -> str:
    """A YAML scalar that survives a colon, a quote or a newline in a Chinese description."""
    text = str(value or '').replace('\n', ' ').strip()
    return json.dumps(text, ensure_ascii=False)


def render(spec) -> str:
    """One skill as ``SKILL.md``: frontmatter the harness reads, body it loads on demand."""
    description = str(getattr(spec, 'description', '') or '').strip()
    if not description:
        description = str(getattr(spec, 'description_key', '') or spec.id)
    tools = ' '.join(str(name) for name in getattr(spec, 'tools', ()) or ())
    context = ' '.join(str(name) for name in getattr(spec, 'context', ()) or ())
    requires = ' '.join(sorted(str(name) for name in getattr(spec, 'requires', ()) or ()))
    ask_policy = str(getattr(spec, 'ask_policy', 'auto') or 'auto')
    # Agent Skills requires a lowercase name with single hyphens; a product id may use underscores
    # (`model_tuning`), so the file name is hyphenated and `source_id` keeps the product's spelling.
    lines = [
        '---',
        f'name: {_scalar(str(spec.id).replace("_", "-"))}',
        f'description: {_scalar(description)}',
        'metadata:',
        f'  source_id: {_scalar(spec.id)}',
        f'  include_tools: {_scalar(tools)}',
        f'  context: {_scalar(context)}',
        f'  requires: {_scalar(requires)}',
        f'  ask_policy: {_scalar(ask_policy)}',
        '---',
        '',
        str(getattr(spec, 'prompt', '') or '').rstrip(),
        '',
    ]
    return '\n'.join(lines)


def sync(root: str | Path, specs: dict) -> list[str]:
    """Write every changed skill under ``<root>/skills/<id>/SKILL.md``; returns the ids it touched."""
    base = Path(root) / 'skills'
    changed: list[str] = []
    for skill_id, spec in specs.items():
        folder = base / str(skill_id)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / 'SKILL.md'
        text = render(spec)
        if path.exists() and path.read_text(encoding='utf-8') == text:
            continue
        path.write_text(text, encoding='utf-8')
        changed.append(str(skill_id))
    return changed
