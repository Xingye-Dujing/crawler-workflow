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


def _folder(skill_id: str) -> str:
    """The Agent Skills name, which is also the directory the framework discovers.

    Lowercase with single hyphens: a product id may use underscores (``model_tuning``), and the
    framework refuses a ``SKILL.md`` whose ``name`` does not match its directory, printing a spec
    warning for every such skill on every start.
    """
    return str(skill_id).replace('_', '-')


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
    # (`model_tuning`), so the folder and the name are both hyphenated and `source_id` keeps the
    # product's spelling.
    lines = [
        '---',
        f'name: {_scalar(_folder(spec.id))}',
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


def _source_id(path: Path) -> str:
    """The ``source_id`` our renderer wrote into the frontmatter, or '' for a file we did not write."""
    try:
        text = path.read_text(encoding='utf-8')
    except OSError:
        return ''
    for line in text.splitlines()[:16]:
        if line.strip().startswith('source_id:'):
            try:
                return str(json.loads(line.split(':', 1)[1].strip() or '""'))
            except ValueError:
                return ''
    return ''


def _prune(base: Path, live: set[str]) -> list[str]:
    """Remove a GENERATED skill the declaration no longer holds (a switched-off panel's skill).

    The harness discovers skills from disk, so leaving the folder would keep offering a skill the
    panel that owns it has withdrawn. A folder whose SKILL.md carries no ``source_id`` is not ours
    and stays untouched.
    """
    removed: list[str] = []
    if not base.is_dir():
        return removed
    for folder in sorted(base.iterdir()):
        if not folder.is_dir():
            continue
        skill_id = _source_id(folder / 'SKILL.md')
        if not skill_id or _folder(skill_id) in live:
            continue
        (folder / 'SKILL.md').unlink(missing_ok=True)
        try:
            folder.rmdir()
        except OSError:
            continue
        removed.append(skill_id)
    return removed


def sync(root: str | Path, specs: dict) -> list[str]:
    """Write every changed skill under ``<root>/skills/<id>/SKILL.md``; returns the ids it touched.

    A skill that is no longer declared is removed with its folder, so ``specs`` is the whole truth
    about what the harness can load rather than an addition to whatever was there before.
    """
    base = Path(root) / 'skills'
    changed: list[str] = []
    for skill_id, spec in specs.items():
        folder = base / _folder(skill_id)
        _drop_legacy(base, str(skill_id), folder)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / 'SKILL.md'
        text = render(spec)
        if path.exists() and path.read_text(encoding='utf-8') == text:
            continue
        path.write_text(text, encoding='utf-8')
        changed.append(str(skill_id))
    changed.extend(_prune(base, {_folder(str(skill_id)) for skill_id in specs}))
    return changed


def _drop_legacy(base: Path, skill_id: str, folder: Path) -> None:
    """Remove an underscore folder written before the hyphen rule.

    The framework discovers directories, so the old ``model_tuning/`` would come back as a SECOND
    skill whose name does not match its folder — the exact warning this rename removes. Only a
    folder holding nothing but our generated file is removed.
    """
    legacy = base / str(skill_id)
    if legacy == folder or not legacy.is_dir():
        return
    entries = list(legacy.iterdir())
    if [entry.name for entry in entries] != ['SKILL.md']:
        return
    (legacy / 'SKILL.md').unlink()
    legacy.rmdir()
