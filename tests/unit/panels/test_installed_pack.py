"""An installed panel pack joins the boot map, and disabling or removing it takes it away."""

from __future__ import annotations

import contextlib
import json
from pathlib import Path

import pytest
from panel_host import catalog, layout

from services import plugins

pytestmark = pytest.mark.unit

ACCOUNT = 'u_0123456789ab'
ENV = {'kind': 'local_web', 'capabilities': {'cmd_exec': True, 'user_files': True}}


def _pack(**overrides) -> dict:
    payload = {
        'id': 'com.acme.notes',
        'name': 'Acme notes',
        'version': '1.0.0',
        'kind': 'panel-pack',
        'api': 1,
        'permissions': ['read:project'],
        'panels': [
            {
                'id': 'acme_notes',
                'title': 'Acme notes',
                'placement': {'host': 'island', 'region': 'main', 'order': 200},
                'renderer': 'schema',
                'schema': {'view': 'list', 'operation': 'dataset.list'},
                'permissions': ['read:project'],
                'resources': ['dataset.list'],
            }
        ],
    }
    payload.update(overrides)
    return payload


def _client_pack(**overrides) -> dict:
    payload = _pack(
        permissions=['read:project', 'code:execute'],
        panels=[
            {
                'id': 'acme_board',
                'title': 'Acme board',
                'placement': {'host': 'island', 'region': 'main'},
                'renderer': 'client',
                'client': 'board.js',
                'permissions': ['read:project'],
            }
        ],
    )
    payload.update(overrides)
    return payload


@pytest.fixture(autouse=True)
def clean():
    from services.plugins import ledger

    def drop():
        with contextlib.suppress(OSError):
            ledger.path(ACCOUNT).unlink()
        layout.path(ACCOUNT).unlink(missing_ok=True)

    drop()
    yield
    drop()


def _entry(boot: dict, panel_id: str):
    return next((item for item in boot['entries'] if item['id'] == panel_id), None)


def test_an_installed_panel_appears_in_the_boot_map_with_its_owner():
    plugins.install(ACCOUNT, _pack())
    boot = catalog.boot(ACCOUNT, 'island', ENV)
    row = _entry(boot, 'acme_notes')
    assert row is not None
    assert row['owner'] == 'com.acme.notes'
    assert row['title'] == 'Acme notes'
    assert row['enabled'] is True and row['withheld'] is False
    assert row['placements'][0]['renderer'] == 'schema'
    assert row['health'] == {'state': 'active'}


def test_disabling_the_pack_withholds_the_panel_and_reenabling_restores_it():
    plugins.install(ACCOUNT, _pack())
    plugins.toggle(ACCOUNT, 'com.acme.notes', False)
    row = _entry(catalog.boot(ACCOUNT, 'island', ENV), 'acme_notes')
    assert row['withheld'] is True and row['enabled'] is False
    assert row['health'] == {'state': 'disabled'}
    plugins.toggle(ACCOUNT, 'com.acme.notes', True)
    assert _entry(catalog.boot(ACCOUNT, 'island', ENV), 'acme_notes')['enabled'] is True


def test_uninstalling_removes_the_declaration():
    plugins.install(ACCOUNT, _pack())
    assert _entry(catalog.boot(ACCOUNT, 'island', ENV), 'acme_notes') is not None
    plugins.uninstall(ACCOUNT, 'com.acme.notes')
    assert _entry(catalog.boot(ACCOUNT, 'island', ENV), 'acme_notes') is None


def test_a_panel_id_that_shadows_a_builtin_is_refused():
    with pytest.raises(Exception) as refused:
        plugins.install(ACCOUNT, _pack(panels=[{**_pack()['panels'][0], 'id': 'chat'}]))
    assert getattr(refused.value, 'key', '') == 'plugin.builtinConflict'


def test_a_panel_may_not_claim_a_permission_the_pack_did_not_request():
    with pytest.raises(Exception) as refused:
        plugins.install(ACCOUNT, _pack(panels=[{**_pack()['panels'][0], 'permissions': ['write:project']}]))
    assert getattr(refused.value, 'key', '') == 'plugin.invalid'


def test_a_panel_entry_is_validated_by_the_panel_contract():
    with pytest.raises(Exception) as refused:
        plugins.install(
            ACCOUNT, _pack(panels=[{**_pack()['panels'][0], 'placement': {'host': 'island', 'region': 'dock'}}])
        )
    assert getattr(refused.value, 'key', '') == 'plugin.invalid'


def test_a_schema_panel_may_not_declare_actions():
    """A data panel is read-only: a write needs a client half or a built-in renderer."""
    with pytest.raises(Exception) as refused:
        plugins.install(ACCOUNT, _pack(panels=[{**_pack()['panels'][0], 'actions': ['panel.set']}]))
    assert getattr(refused.value, 'key', '') == 'plugin.invalid'


def test_a_schema_operation_must_be_one_of_the_panels_resources():
    entry = {**_pack()['panels'][0], 'schema': {'view': 'list', 'operation': 'panel.set'}}
    with pytest.raises(Exception) as refused:
        plugins.install(ACCOUNT, _pack(panels=[entry]))
    assert getattr(refused.value, 'key', '') == 'plugin.invalid'


def test_a_panel_may_not_declare_contributions_its_module_owns():
    """Commands/previews/tool cards are module exports; a manifest field would register nothing."""
    for field in ('previews', 'tool_uis', 'commands'):
        with pytest.raises(Exception) as refused:
            plugins.install(ACCOUNT, _pack(panels=[{**_pack()['panels'][0], field: []}]))
        assert getattr(refused.value, 'key', '') == 'plugin.invalid'
        assert field in refused.value.detail


def test_a_pack_may_not_declare_builtin_only_panel_fields():
    """The installed-pack adapter reads only a surface's facts; a capability field here is dead."""
    for field in ('tools', 'skills', 'context_key', 'local_only'):
        with pytest.raises(Exception) as refused:
            plugins.install(ACCOUNT, _pack(panels=[{**_pack()['panels'][0], field: True}]))
        assert getattr(refused.value, 'key', '') == 'plugin.invalid'
        assert field in refused.value.detail


def test_a_pack_may_not_declare_event_subscriptions():
    with pytest.raises(Exception) as refused:
        plugins.install(ACCOUNT, _pack(panels=[{**_pack()['panels'][0], 'events': ['run.finished']}]))
    assert getattr(refused.value, 'key', '') == 'plugin.invalid'
    assert 'event' in refused.value.detail


def test_a_client_panel_must_run_in_the_island():
    """The classic page has no local-code host; a client half there would be unreachable."""
    with pytest.raises(Exception) as refused:
        plugins.install(
            ACCOUNT,
            _client_pack(
                panels=[
                    {
                        'id': 'acme_board',
                        'title': 'Acme board',
                        'placement': {'host': 'classic', 'region': 'dock'},
                        'renderer': 'client',
                        'client': 'board.js',
                        'permissions': ['read:project'],
                    }
                ]
            ),
        )
    assert getattr(refused.value, 'key', '') == 'plugin.invalid'


def test_a_data_panel_may_not_declare_a_client_file():
    """Only a `client` renderer has a browser half; a stray file on a schema panel is a dead
    declaration, and the host would read it as the panel's module."""
    with pytest.raises(Exception) as refused:
        plugins.install(ACCOUNT, _pack(panels=[{**_pack()['panels'][0], 'client': 'board.js'}]))
    assert getattr(refused.value, 'key', '') == 'plugin.invalid'


def test_a_stored_data_panel_with_a_stray_client_field_stays_a_data_panel():
    """A pack stored before that rule still answers as the schema panel it declared."""
    from services.plugins import ledger

    plugins.install(ACCOUNT, _pack())
    rows = ledger.read(ACCOUNT)
    manifest = json.loads(rows['com.acme.notes']['manifest'])
    manifest['panels'][0]['client'] = 'gone.js'
    rows['com.acme.notes']['manifest'] = json.dumps(manifest)
    ledger.write(ACCOUNT, rows)
    row = _entry(catalog.boot(ACCOUNT, 'island', ENV), 'acme_notes')
    assert row['health'] == {'state': 'active'}, 'an unused client field is not a missing module'
    assert row['client'] == ''


def test_a_client_panel_is_code_and_is_refused_on_a_cloud_host(monkeypatch):
    from core.config import Config

    monkeypatch.setattr(Config, 'CLOUD_MODE', True)
    with pytest.raises(Exception) as refused:
        plugins.install(ACCOUNT, _client_pack())
    assert getattr(refused.value, 'key', '') == 'plugin.codeCloudRefused'


def test_a_client_panel_must_request_code_execute():
    with pytest.raises(Exception) as refused:
        plugins.install(ACCOUNT, _client_pack(permissions=['read:project']))
    assert getattr(refused.value, 'key', '') == 'plugin.invalid'


def test_a_client_panel_whose_file_is_missing_is_refused():
    with pytest.raises(Exception) as refused:
        plugins.install(ACCOUNT, _client_pack())
    assert getattr(refused.value, 'key', '') == 'plugin.codeFailed'


def _tmp_root(account: str) -> str:
    from runtime import paths

    return paths.for_account(account).ai_plugins_dir


def test_a_client_panel_serves_its_browser_half_and_reports_it():
    root = Path(_tmp_root(ACCOUNT))
    root.mkdir(parents=True, exist_ok=True)
    (root / 'board.js').write_text('export default function Board() { return null }\n', encoding='utf-8')
    plugins.install(ACCOUNT, _client_pack())
    row = _entry(catalog.boot(ACCOUNT, 'island', ENV), 'acme_board')
    assert row['client'] == '/api/panels/acme_board/client.js'
    assert catalog.client_file(ACCOUNT, 'acme_board').endswith('board.js')


def test_a_pack_change_publishes_to_the_panel_bus():
    """A watching island learns about install/toggle/uninstall without polling."""
    from panel_host import events

    client = events.subscribe()
    try:
        plugins.install(ACCOUNT, _pack())
        plugins.toggle(ACCOUNT, 'com.acme.notes', False)
        plugins.uninstall(ACCOUNT, 'com.acme.notes')
        seen = [client.get_nowait()['panel'] for _ in range(3)]
    finally:
        events.unsubscribe(client)
    assert seen == ['com.acme.notes'] * 3


def test_a_client_panel_is_refused_by_health_on_a_cloud_map():
    root = Path(_tmp_root(ACCOUNT))
    root.mkdir(parents=True, exist_ok=True)
    (root / 'board.js').write_text('export default function Board() { return null }\n', encoding='utf-8')
    plugins.install(ACCOUNT, _client_pack())
    row = _entry(catalog.boot(ACCOUNT, 'island', {'kind': 'cloud', 'capabilities': {}}), 'acme_board')
    assert row['health'] == {'state': 'failed', 'reason': 'cloud_refused'}
