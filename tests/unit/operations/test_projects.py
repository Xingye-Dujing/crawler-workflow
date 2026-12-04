"""A project is a directory an agent and a human both edit; the revision is what makes that safe."""

from __future__ import annotations

import json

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
