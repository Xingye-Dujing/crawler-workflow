"""Generated ``SKILL.md`` files follow the declarations, deletion included.

The harness discovers skills from disk, so an addition-only sync would keep offering a skill whose
owning panel was switched off. A folder the product did not write carries no ``source_id`` and is
left alone.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from ai_host.harness import skills

pytestmark = pytest.mark.unit


def _spec(skill_id: str) -> SimpleNamespace:
    return SimpleNamespace(
        id=skill_id,
        description=f'{skill_id} description',
        description_key=skill_id,
        tools=(),
        context=('project',),
        requires=(),
        ask_policy='auto',
        prompt=f'Run {skill_id}.',
    )


def test_a_skill_no_longer_declared_is_removed_with_its_folder(tmp_path):
    skills.sync(tmp_path, {'keep': _spec('keep'), 'gone': _spec('gone')})
    assert (tmp_path / 'skills' / 'gone' / 'SKILL.md').is_file()
    touched = skills.sync(tmp_path, {'keep': _spec('keep')})
    assert 'gone' in touched
    assert not (tmp_path / 'skills' / 'gone').exists(), 'the engine would still discover it'
    assert (tmp_path / 'skills' / 'keep' / 'SKILL.md').is_file()


def test_a_folder_the_product_did_not_write_survives_the_prune(tmp_path):
    folder = tmp_path / 'skills' / 'mine'
    folder.mkdir(parents=True)
    (folder / 'SKILL.md').write_text('---\nname: mine\n---\n', encoding='utf-8')
    skills.sync(tmp_path, {'keep': _spec('keep')})
    assert (folder / 'SKILL.md').is_file(), 'a hand-written skill is not a generated one'
