"""Plugin packs: validated, installed once, and only a skill pack actually reaches the harness."""

from __future__ import annotations

import pytest
from ai_host.harness import plugins
from ai_host.store import Store

pytestmark = pytest.mark.unit


def _manifest(**overrides):
    payload = {
        'id': 'com.acme.pack',
        'name': 'Acme',
        'version': '1.0.0',
        'kind': 'skill-pack',
        'api': 1,
        'permissions': [],
        'skills': [
            {
                'id': 'acme_skill',
                'name': 'Acme 技能',
                'description': '一份测试技能',
                'prompt': '做点事',
                'tools': ['dataset_query'],
            }
        ],
    }
    payload.update(overrides)
    return payload


@pytest.fixture
def store(tmp_path):
    return Store(str(tmp_path / 'ai.db'))


def test_a_skill_pack_installs_and_reaches_the_overlay(store):
    row = plugins.install(store, _manifest(), 'a1')
    assert row['enabled'] is True and row['activation'] == 'active'
    assert [item['id'] for item in plugins.list_installed(store)] == ['com.acme.pack']
    overlay = plugins.skill_overlay(store, 'a1')
    assert overlay['acme_skill'].prompt == '做点事'
    assert overlay['acme_skill'].tools == ('dataset_query',)

    plugins.toggle(store, 'com.acme.pack', 'a1', False)
    assert plugins.skill_overlay(store, 'a1') == {}
    assert plugins.uninstall(store, 'com.acme.pack') is True
    assert plugins.list_installed(store) == []


def test_a_duplicate_or_a_builtin_collision_is_refused_by_name(store):
    plugins.install(store, _manifest(), 'a1')
    with pytest.raises(Exception) as duplicate:
        plugins.install(store, _manifest(), 'a1')
    assert 'plugin.duplicate' in str(duplicate.value)

    collision = _manifest(id='com.acme.other', skills=[{'id': 'workflow', 'prompt': 'x'}])
    with pytest.raises(Exception) as conflict:
        plugins.install(store, collision, 'a1')
    assert 'plugin.builtinConflict' in str(conflict.value)


def test_a_tool_pack_is_refused_instead_of_pretending_it_is_active(store):
    with pytest.raises(Exception) as refused:
        plugins.install(store, _manifest(kind='tool-pack', permissions=['net:http'], skills=[]), 'a1')
    assert 'plugin.kindUnsupported' in str(refused.value)
    assert plugins.list_installed(store) == []
