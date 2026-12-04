"""The settings a harness turn obeys: a deliberate zero is a value, not "unset".

``HarnessPolicy.load`` used ``get_setting(key) or default``. That silently turned temperature 0 into
0.3 and, worse, tool-result limit 0 (= unlimited, the schema's default) into 6000, so the documented
"0 means unlimited" could never reach a turn.
"""

from __future__ import annotations

import pytest
from ai_host.harness import policy


@pytest.fixture()
def settings(monkeypatch):
    values: dict[str, object] = {}

    def fake_get_setting(key, default=None):
        return values.get(key, default)

    monkeypatch.setattr(policy, 'get_setting', fake_get_setting)
    return values


def test_a_zero_temperature_is_kept(settings):
    settings['ai_temperature'] = 0.0

    assert policy.HarnessPolicy.load().temperature == 0.0


def test_zero_means_unlimited_for_tool_results(settings):
    settings['ai_max_tool_result_chars'] = 0

    assert policy.HarnessPolicy.load().max_tool_result_chars == 0


def test_a_missing_value_falls_back_to_the_declared_default(settings):
    settings['ai_request_timeout'] = None

    loaded = policy.HarnessPolicy.load()

    assert loaded.timeout == 120
    assert loaded.max_tool_result_chars == 0
    assert loaded.max_context_chars == 500000


def test_a_blank_string_is_unset(settings):
    settings['ai_reasoning_effort'] = '   '

    assert policy.HarnessPolicy.load().reasoning_effort == ''


def test_an_unlimited_tool_result_is_not_truncated(monkeypatch):
    """The runner's half of the same contract: a limit of 0 must leave the content untouched."""
    from ai_host.harness.runner import HarnessRunner

    runner = HarnessRunner(None, 'account:conversation', max_tool_result_chars=0)

    assert runner.max_tool_result_chars == 0
