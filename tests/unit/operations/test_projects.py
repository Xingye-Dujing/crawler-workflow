"""A project is a directory an agent and a human both edit; the revision is what makes that safe."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.projects.store import Project, ProjectError

pytestmark = pytest.mark.unit

WORKFLOW = {'nodes': [{'id': 'n1', 'type': 'name', 'params': {'workflow_name': 'demo'}}], 'connections': []}


def test_init_creates_the_tree_and_is_idempotent(tmp_path):
    project = Project(tmp_path)
    meta = project.init('paper')
    assert meta['name'] == 'paper'
    assert (tmp_path / '.cixi' / 'project.json').is_file()
    for name in ('workflows', 'datasets', 'runs', 'exports'):
        assert (tmp_path / '.cixi' / name).is_dir()
    assert project.init('paper')['name'] == 'paper'


def test_an_empty_root_is_refused_not_read_as_the_current_directory():
    with pytest.raises(ProjectError) as refused:
        Project('')
    assert refused.value.code == 'project.unknown'


def test_a_second_init_with_another_name_is_refused(tmp_path):
    project = Project(tmp_path)
    project.init('one')
    with pytest.raises(ProjectError) as refused:
        project.init('two')
    assert refused.value.code == 'project.exists'


def test_write_then_read_carries_the_revision(tmp_path):
    project = Project(tmp_path)
    project.init('paper')
    created = project.workflow_write('demo', WORKFLOW)
    assert created['revision']
    found = project.workflow_read('demo')
    assert found['revision'] == created['revision']
    assert found['workflow']['nodes'] == WORKFLOW['nodes']
    assert project.workflow_list() == [{'name': 'demo', 'revision': created['revision']}]


def test_a_stale_revision_is_refused_not_overwritten(tmp_path):
    project = Project(tmp_path)
    project.init('paper')
    project.workflow_write('demo', WORKFLOW)
    with pytest.raises(ProjectError) as refused:
        project.workflow_write('demo', WORKFLOW, 'not-the-current-revision')
    assert refused.value.code == 'workflow.revision_conflict'


def test_a_new_file_needs_an_empty_revision_and_an_existing_one_does_not(tmp_path):
    project = Project(tmp_path)
    project.init('paper')
    created = project.workflow_write('demo', WORKFLOW)
    with pytest.raises(ProjectError):
        project.workflow_write('demo', WORKFLOW, '')  # a blind overwrite of the existing file
    changed = dict(WORKFLOW, settings={'title': 'x'})
    written = project.workflow_write('demo', changed, created['revision'])
    assert written['revision'] != created['revision']


def test_status_reports_the_counts(tmp_path):
    project = Project(tmp_path)
    project.init('paper')
    project.workflow_write('demo', WORKFLOW)
    status = project.status()
    assert status['name'] == 'paper'
    assert status['workflows'] == 1
    assert status['datasets'] == 0


def test_status_counts_the_run_ledger_and_the_export_files(tmp_path):
    import pandas as pd
    from runtime.stores import register_dataset_result

    from services.projects.store import bind, unbind
    from services.runs.store import RunStore

    project = Project(tmp_path)
    project.init('paper')
    ledger = RunStore(str(project.runs_dir / 'runs.db'))
    try:
        ledger.start_run('run-1', 'demo', 'fp')
    finally:
        ledger.close()
    assert project.status()['runs'] == 1
    bind(tmp_path)
    try:
        register_dataset_result(pd.DataFrame({'text': ['a row']}), name='one.csv')
    finally:
        unbind()
    assert project.status()['datasets'] == 1, 'the count is the project library, not files in the folder'
    (project.exports_dir / 'figure.png').write_bytes(b'x')
    (project.exports_dir / 'group').mkdir()
    (project.exports_dir / 'group' / 'figure.pdf').write_bytes(b'x')
    assert project.status()['exports'] == 2


def test_the_run_store_moves_with_the_open_project(tmp_path):
    from runtime.stores import get_run_store

    from services.projects.store import bind, unbind

    project = Project(tmp_path)
    project.init('paper')
    bind(tmp_path)
    try:
        store = get_run_store()
        assert Path(store.db_path) == project.runs_dir / 'runs.db'
        store.save_queue([{'id': 'parked', 'workflow_name': 'demo'}])
        assert [row['id'] for row in get_run_store().load_queue()] == ['parked']
    finally:
        unbind()
    # Closing the project returns the scope to its account ledger, which never saw that entry.
    assert Path(get_run_store().db_path) != project.runs_dir / 'runs.db'
    assert get_run_store().load_queue() == []


def test_the_dataset_library_moves_with_the_open_project(tmp_path):
    import pandas as pd
    from runtime.stores import get_dataset_store, register_dataset_result

    from services.projects.store import bind, unbind

    project = Project(tmp_path)
    project.init('paper')
    account_id, _ = register_dataset_result(pd.DataFrame({'text': ['account row']}), name='account.csv')
    bind(tmp_path)
    try:
        assert Path(get_dataset_store().db_path) == project.datasets_dir / 'datasets.db'
        assert get_dataset_store().get(account_id) is None, 'no fallback to the account library'
        project_id, _ = register_dataset_result(pd.DataFrame({'text': ['project row']}), name='project.csv')
        assert get_dataset_store().get(project_id) is not None
    finally:
        unbind()
    assert get_dataset_store().get(account_id) is not None, 'closing the project returns the account library'
    assert get_dataset_store().get(project_id) is None


def test_switching_projects_is_refused_while_a_run_is_live(tmp_path):
    from runtime.state import execution_state

    from services.projects.store import bind, unbind

    Project(tmp_path).init('paper')
    execution_state['running'] = True
    try:
        with pytest.raises(ProjectError) as refused:
            bind(tmp_path)
        assert refused.value.code == 'project.busy'
        with pytest.raises(ProjectError):
            unbind()
    finally:
        execution_state['running'] = False
    bind(tmp_path)
    unbind()


def test_switching_projects_is_refused_while_a_run_is_queued(tmp_path):
    from runtime.state import _RUN_QUEUE

    from services.projects.store import bind

    Project(tmp_path).init('paper')
    _RUN_QUEUE.append({'id': 'parked', 'user_id': '', 'workflow_name': 'demo'})
    try:
        with pytest.raises(ProjectError) as refused:
            bind(tmp_path)
        assert refused.value.code == 'project.busy'
    finally:
        _RUN_QUEUE.clear()


def test_operations_are_registered_and_the_cli_can_write(tmp_path, capsys):
    from surfaces import cli

    assert cli.main(['project', 'init', str(tmp_path), '--name', 'paper', '--json']) == 0
    capsys.readouterr()
    workflow = tmp_path / 'wf.json'
    workflow.write_text(json.dumps(WORKFLOW), encoding='utf-8')
    assert cli.main(['project', 'workflow_write', str(tmp_path), 'demo', '--workflow', f'@{workflow}', '--json']) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload['ok'] and payload['revision']
    assert cli.main(['project', 'workflow_read', str(tmp_path), 'demo', '--json']) == 0
    assert json.loads(capsys.readouterr().out)['workflow']['name'] == 'demo'


def test_a_dry_run_previews_without_creating_the_file(tmp_path, capsys):
    from surfaces import cli

    assert cli.main(['project', 'init', str(tmp_path), '--name', 'paper', '--json']) == 0
    capsys.readouterr()
    workflow = tmp_path / 'wf.json'
    workflow.write_text(json.dumps(WORKFLOW), encoding='utf-8')
    assert (
        cli.main(
            [
                'project',
                'workflow_write',
                str(tmp_path),
                'demo',
                '--workflow',
                f'@{workflow}',
                '--dry-run',
                '--json',
            ]
        )
        == 0
    )
    payload = json.loads(capsys.readouterr().out)
    assert payload['dry_run'] is True and payload['would_write'] is True
    assert not (tmp_path / '.cixi' / 'workflows' / 'demo.json').exists()
    assert cli.main(['project', 'workflow_list', str(tmp_path), '--json']) == 0
    assert json.loads(capsys.readouterr().out)['workflows'] == []


def test_a_mutation_is_audited_and_a_secret_is_redacted(tmp_path, caplog):
    from capabilities_kernel import operations
    from surfaces import project as project_operations

    project_operations.register_project_operations()
    Project(tmp_path).init('paper')
    operation = operations.get('project.workflow_write')
    with caplog.at_level('INFO', logger='ai.auditLog'):
        operations.run(
            operation,
            {
                'project': str(tmp_path),
                'name': 'demo',
                'workflow': WORKFLOW,
                'expected_revision': '',
                'dry_run': True,
                'api_key': 'sk-must-not-appear',
            },
            {'caller': 'cli', 'account': 'a1'},
        )
    line = next(record.getMessage() for record in caplog.records if record.name == 'ai.auditLog')
    assert 'operation=project.workflow_write' in line
    assert 'dry_run=True' in line
    assert 'sk-must-not-appear' not in line
    assert 'api_key=***' in line


def test_a_read_is_not_audited(tmp_path, caplog):
    from capabilities_kernel import operations
    from surfaces import project as project_operations

    project_operations.register_project_operations()
    Project(tmp_path).init('paper')
    with caplog.at_level('INFO', logger='ai.auditLog'):
        operations.run(operations.get('project.status'), {'project': str(tmp_path)}, {'caller': 'cli'})
    assert not [record for record in caplog.records if record.name == 'ai.auditLog']


def test_opening_a_project_moves_the_canvas_manager(tmp_path):
    from runtime.stores import get_workflow_manager

    from services.projects.store import bind, unbind

    project = Project(tmp_path)
    project.init('paper')
    workflows = (tmp_path / '.cixi' / 'workflows').resolve()
    bind(tmp_path)
    try:
        manager = get_workflow_manager()
        assert Path(manager.workflow_dir).resolve() == workflows
        manager.save('demo', WORKFLOW)
        assert (workflows / 'demo.json').is_file()
    finally:
        unbind()
    assert Path(get_workflow_manager().workflow_dir).resolve() != workflows


def test_opening_something_that_is_not_a_project_is_refused(tmp_path):
    from runtime import paths, project_context

    from services.projects.store import active_project, bind

    with pytest.raises(ProjectError) as refused:
        bind(tmp_path)
    assert refused.value.code == 'project.unknown'
    assert active_project() is None
    assert project_context.root(paths.scope().data_dir) is None
