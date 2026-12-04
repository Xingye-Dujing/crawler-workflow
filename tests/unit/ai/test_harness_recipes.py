"""Recipe runs: the current step moves only on its own tool's result, and a skip stays visible."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


@pytest.fixture
def runs(tmp_path):
    from ai_host.harness.recipes import RecipeRuns
    from ai_host.store import Store

    store = Store(str(tmp_path / 'ai.db'))
    conversation = store.create_conversation('a1', '配方')
    return RecipeRuns(store, conversation['id'], 'a1'), store


def test_a_recipe_starts_at_its_first_step(runs):
    runner, _store = runs
    state = runner.ensure('dataset_answer')
    assert state['status'] == 'running'
    assert state['step_index'] == 0
    assert state['current']['tool'] == 'dataset_profile'


def test_only_the_current_steps_tool_advances(runs):
    runner, _store = runs
    runner.ensure('dataset_answer')

    assert runner.observe('dataset_query', {'ok': True}, False)['step_index'] == 0
    advanced = runner.observe('dataset_profile', {'ok': True, 'rows': 10}, False)
    assert advanced['step_index'] == 1
    assert advanced['current']['tool'] == 'dataset_peek'
    assert [row['status'] for row in advanced['steps']][:2] == ['done', 'current']


def test_a_failed_tool_keeps_the_step_open(runs):
    runner, _store = runs
    runner.ensure('dataset_answer')
    state = runner.observe('dataset_profile', {'ok': False}, True)
    assert state['step_index'] == 0
    assert state['steps'][0]['status'] == 'failed'


def test_a_skip_is_recorded_and_moves_on(runs):
    runner, store = runs
    run = runner.ensure('dataset_answer')
    state = runner.skip('用户选择跳过')
    assert state['step_index'] == 1
    evidence = store.recipe_evidence(run['run_id'])
    assert evidence[0]['kind'] == 'skipped'
    assert evidence[0]['payload']['reason'] == '用户选择跳过'
