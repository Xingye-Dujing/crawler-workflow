"""The audit ledger: one durable row per mutation, queryable, bounded, never secret."""

from __future__ import annotations

import json

import pytest
from capabilities_kernel import operations
from capabilities_kernel.operations import Operation, OperationError
from core.config import Config

from services import audit

pytestmark = pytest.mark.unit


def _operation(*, read_only: bool = False, approval: bool = False, handler=None) -> Operation:
    def write(_args: dict, _ctx: dict) -> dict:
        return {'ok': True, 'run_id': 'run-1'}

    return Operation(
        id='audit.probe',
        title='Audit probe',
        description='A probe operation no surface registers.',
        input_schema={'type': 'object', 'properties': {'api_key': {'type': 'string'}}},
        handler=handler or write,
        annotations={
            'readOnlyHint': read_only,
            'destructiveHint': not read_only,
            'idempotentHint': read_only,
        },
        approval=approval,
    )


@pytest.fixture(autouse=True)
def _own_ledger(monkeypatch, tmp_path):
    """The ledger resolves its path at call time, so this moves it into the test's own tree."""
    monkeypatch.setattr(Config, 'DATA_DIR', str(tmp_path / 'data'))


def test_a_mutation_files_one_row_and_a_read_files_none():
    operations.run(
        _operation(),
        {'api_key': 'sk-must-not-appear'},
        {'caller': 'cli', 'account': 'u1', 'approved': True},
    )
    rows = audit.tail()
    assert len(rows) == 1
    row = rows[0]
    assert row['operation'] == 'audit.probe'
    assert row['caller'] == 'cli' and row['account'] == 'u1'
    assert row['result'] == 'ok' and row['run_id'] == 'run-1'
    assert 'sk-must-not-appear' not in row['args']
    assert 'api_key=***' in row['args']

    operations.run(_operation(read_only=True), {}, {'caller': 'cli'})
    assert len(audit.tail()) == 1, 'a read is not an event'


def test_a_refusal_is_filed_with_its_code_and_the_handler_never_runs():
    calls = []

    def handler(_args: dict, _ctx: dict) -> dict:
        calls.append(1)
        return {'ok': True}

    with pytest.raises(OperationError) as refused:
        operations.run(_operation(approval=True, handler=handler), {}, {'caller': 'mcp'})
    assert refused.value.code == 'approval.required'
    assert calls == [], 'an unapproved call must not reach the handler'
    assert audit.tail()[0]['result'] == 'approval.required'


def test_the_stored_summary_is_cut_short():
    operations.run(_operation(), {'api_key': 'x' * 2000}, {'caller': 'cli', 'approved': True})
    assert len(audit.tail()[0]['args']) <= 600


def test_the_ledger_is_bounded_and_keeps_the_newest(monkeypatch):
    monkeypatch.setattr(audit, 'MAX_BYTES', 400)
    monkeypatch.setattr(audit, 'KEEP_LINES', 5)
    for index in range(20):
        audit.record(f'probe.{index}', caller='mcp', args_summary=f'i={index}')
    lines = audit.path().read_text(encoding='utf-8').splitlines()
    assert len(lines) <= 5
    newest = [row['operation'] for row in audit.tail(5)]
    assert newest[0] == 'probe.19'


def test_the_query_returns_newest_first_and_filters_by_operation_and_caller():
    audit.record('a.one', caller='cli')
    audit.record('b.two', caller='mcp')
    audit.record('a.one', caller='mcp')
    assert [row['operation'] for row in audit.tail()] == ['a.one', 'b.two', 'a.one']
    assert [row['caller'] for row in audit.tail(operation='a.one')] == ['mcp', 'cli']
    assert len(audit.tail(caller='cli')) == 1


def test_the_audit_operation_reads_the_ledger_through_the_registry():
    from surfaces import product

    product.register_product_operations()
    audit.record('project.workflow_write', caller='mcp', args_summary='name=demo')
    audit.record('export.delete', caller='cli', args_summary='name=gone.csv')
    found = operations.run(
        operations.get('operation.audit'),
        {'limit': 5, 'caller': 'mcp'},
        {'caller': 'cli'},
    )
    assert found['ok'] is True and found['count'] == 1
    assert found['entries'][0]['operation'] == 'project.workflow_write'
    assert json.dumps(found)  # the payload is JSON-serializable for every surface
