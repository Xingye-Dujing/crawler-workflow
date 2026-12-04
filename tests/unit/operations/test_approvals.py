"""Consent for a spending/destructive operation: inline (``--yes``) or a local grant for one call."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from core.config import Config

from services import approvals

pytestmark = pytest.mark.unit


def _own_root(monkeypatch, tmp_path) -> Path:
    """Both the grant store and the export folder the probe deletes from."""
    monkeypatch.setattr(Config, 'DATA_DIR', str(tmp_path / 'data'))
    monkeypatch.setattr(Config, 'EXPORT_DIR', str(tmp_path / 'data' / 'exports'))
    target = Path(Config.EXPORT_DIR)
    target.mkdir(parents=True, exist_ok=True)
    return target


def test_a_digest_binds_the_operation_and_its_arguments():
    base = approvals.digest('workflow.run', {'name': 'demo', 'mode': 'serial'})
    assert base == approvals.digest('workflow.run', {'mode': 'serial', 'name': 'demo'})
    assert base != approvals.digest('workflow.run', {'name': 'other', 'mode': 'serial'})
    assert base != approvals.digest('workflow.delete', {'name': 'demo', 'mode': 'serial'})
    # A dry run is the same call with a preview, not another input.
    assert base == approvals.digest('workflow.run', {'name': 'demo', 'mode': 'serial', 'dry_run': True})


def test_a_grant_allows_exactly_one_call(monkeypatch, tmp_path):
    _own_root(monkeypatch, tmp_path)
    value = approvals.digest('workflow.run', {'name': 'demo'})
    assert approvals.consume(value) is False, 'no grant yet'
    approvals.grant(value)
    assert [row['digest'] for row in approvals.pending()] == [value]
    assert approvals.consume(value) is True
    assert approvals.consume(value) is False, 'a grant is single use'
    assert approvals.pending() == []


def test_an_expired_grant_is_removed_not_honoured(monkeypatch, tmp_path):
    _own_root(monkeypatch, tmp_path)
    value = approvals.digest('workflow.run', {'name': 'demo'})
    approvals.grant(value, ttl=-1)
    assert approvals.consume(value) is False
    assert approvals.pending() == []


def test_a_value_that_is_not_a_digest_is_refused(monkeypatch, tmp_path):
    _own_root(monkeypatch, tmp_path)
    with pytest.raises(ValueError):
        approvals.grant('../../etc/passwd')
    assert approvals.consume('../../etc/passwd') is False


def test_the_cli_refuses_then_a_grant_allows_exactly_one_call(monkeypatch, tmp_path, capsys):
    from surfaces import cli

    exports = _own_root(monkeypatch, tmp_path)
    target = exports / 'junk.csv'
    target.write_text('a\n1\n', encoding='utf-8')
    command = ['export', 'delete', 'junk.csv', '--json']

    assert cli.main(command) == cli.EXIT_REFUSED
    refused = capsys.readouterr().err
    digest = approvals.digest('export.delete', {'name': 'junk.csv'})
    assert 'approval.required' in refused and digest in refused
    assert 'cixi approval grant' in refused
    assert target.is_file(), 'a refused call must not reach the handler'

    assert cli.main(['approval', 'grant', digest, '--json']) == cli.EXIT_OK
    capsys.readouterr()
    assert cli.main(command) == cli.EXIT_OK
    assert json.loads(capsys.readouterr().out)['deleted'] == 'junk.csv'

    assert cli.main(command) == cli.EXIT_REFUSED, 'the grant was spent by the call above'


def test_the_cli_yes_is_consent_and_never_touches_the_grant_store(monkeypatch, tmp_path, capsys):
    from surfaces import cli

    exports = _own_root(monkeypatch, tmp_path)
    (exports / 'junk.csv').write_text('a\n1\n', encoding='utf-8')
    assert cli.main(['export', 'delete', 'junk.csv', '--yes', '--json']) == cli.EXIT_OK
    assert json.loads(capsys.readouterr().out)['deleted'] == 'junk.csv'
    assert approvals.pending() == []
    # Still refused for the same operation once the file is gone and --yes is forgotten.
    assert cli.main(['export', 'delete', 'junk.csv', '--json']) == cli.EXIT_REFUSED


def test_mcp_refuses_until_the_owner_grants_and_then_deletes(monkeypatch, tmp_path):
    from services import mcp

    exports = _own_root(monkeypatch, tmp_path)
    target = exports / 'junk.csv'
    target.write_text('a\n1\n', encoding='utf-8')

    refused = mcp.call_tool('export_delete', {'name': 'junk.csv'})
    assert refused['isError'] is True
    assert 'approval.required' in refused['content'][0]['text']
    assert target.is_file()

    approvals.grant(approvals.digest('export.delete', {'name': 'junk.csv'}))
    done = mcp.call_tool('export_delete', {'name': 'junk.csv'})
    assert not done.get('isError'), done
    assert not target.exists()
