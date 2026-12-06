"""The cross-turn circuit: three retryable failures pause a provider, success clears it.

The transport already retries inside one request. This state is what the NEXT turn reads, so a
reader does not discover the same outage once per message. Deterministic refusals (auth, quota,
model) never bench a provider: a fixed key must go straight through.
"""

import pytest
from ai.providers import circuit

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def clean_circuit():
    circuit.reset_for_tests()
    yield
    circuit.reset_for_tests()


def test_three_retryable_failures_open_and_a_success_closes():
    key = circuit.scope('a1', 'deepseek')
    circuit.record_failure(key, 'ai.rateLimit')
    circuit.record_failure(key, 'ai.network')
    assert circuit.remaining(key) == 0, 'two failures are still a retry'

    circuit.record_failure(key, 'ai.server')
    assert 0 < circuit.remaining(key) <= circuit.COOLDOWN

    circuit.record_success(key)
    assert circuit.remaining(key) == 0


def test_a_deterministic_failure_never_opens_the_circuit():
    key = circuit.scope('a1', 'deepseek')
    for _ in range(circuit.THRESHOLD * 2):
        circuit.record_failure(key, 'ai.unauthorized')
        circuit.record_failure(key, 'ai.quota')
        circuit.record_failure(key, 'ai.modelMissing')
    assert circuit.remaining(key) == 0


def test_the_cooldown_expires_on_the_clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(circuit, '_clock', lambda: now[0])
    key = circuit.scope('a1', 'deepseek')
    for _ in range(circuit.THRESHOLD):
        circuit.record_failure(key, 'ai.network')

    assert circuit.remaining(key) > 0
    now[0] += circuit.COOLDOWN + 1
    assert circuit.remaining(key) == 0
    assert circuit.remaining(key) == 0, 'an expired entry is dropped, not recomputed forever'


def test_one_account_does_not_bench_another():
    failed = circuit.scope('a1', 'deepseek')
    other = circuit.scope('a2', 'deepseek')
    for _ in range(circuit.THRESHOLD):
        circuit.record_failure(failed, 'ai.server')

    assert circuit.remaining(failed) > 0
    assert circuit.remaining(other) == 0


def test_a_finished_turn_tells_the_circuit(monkeypatch):
    key = circuit.scope('a1', 'deepseek')

    for _ in range(circuit.THRESHOLD):
        circuit.note_event('a1', 'deepseek', {'type': 'error', 'key': 'ai.rateLimit'})
    assert circuit.remaining(key) > 0

    circuit.note_event('a1', 'deepseek', {'type': 'done'})
    assert circuit.remaining(key) == 0, 'the provider answered; the next turn must try it again'


def test_a_non_retryable_error_is_not_counted():
    key = circuit.scope('a1', 'deepseek')

    for _ in range(circuit.THRESHOLD):
        circuit.note_event('a1', 'deepseek', {'type': 'error', 'key': 'ai.unauthorized'})

    assert circuit.remaining(key) == 0
