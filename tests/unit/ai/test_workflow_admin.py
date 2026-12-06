"""Saved-workflow management through the domain service, including the delete-only approval rule."""

import json
import os

import pytest
from ai.errors import AIError

pytestmark = pytest.mark.unit


def _saved(manager, name):
    with open(manager.path_for(name), encoding='utf-8') as handle:
        return json.load(handle)


def _payload(label='demo'):
    return {
        'nodes': [
            {
                'id': 'upload-1',
                'type': 'upload',
                'x': 0,
                'y': 0,
                'title': label,
                'params': {'dataset_id': 'ds1'},
            },
            {
                'id': 'output-1',
                'type': 'output',
                'x': 200,
                'y': 0,
                'title': 'Save',
                'params': {'operation': 'save', 'format': 'csv', 'filename': 'export.csv'},
            },
        ],
        'connections': [{'from': 'upload-1', 'to': 'output-1'}],
        'settings': {},
    }


@pytest.fixture
def manager(tmp_path):
    from services.workflows.manager import WorkflowManager

    row = WorkflowManager(str(tmp_path))
    row.save('demo', _payload())
    return row


@pytest.fixture
def wired(monkeypatch, manager):

    monkeypatch.setattr('ai.tools.workflows.workflow_manager', lambda: manager)
    yield manager


def test_list_and_read_return_the_saved_file(wired):
    from ai import tools

    listing = tools.tool_workflow_list({}, {})
    assert listing['count'] == 1
    assert listing['workflows'][0]['name'] == 'demo'
    read = tools.tool_workflow_read({'name': 'demo'}, {})
    assert read['name'] == 'demo'
    assert read['workflow']['nodes'][0]['id'] == 'upload-1'


def test_a_missing_workflow_is_refused_by_name(wired):
    from ai import tools

    with pytest.raises(AIError) as missing:
        tools.tool_workflow_read({'name': 'nope'}, {})
    assert missing.value.key == 'ai.workflowNotFound'


def test_create_writes_a_new_file_and_never_overwrites(wired):
    from ai import tools

    made = tools.tool_workflow_create({'name': 'new-flow', 'workflow': _payload('made')}, {})
    assert made['created'] is True and made['name'] == 'new-flow'
    assert _saved(wired, 'new-flow')['nodes'][0]['title'] == 'made'

    with pytest.raises(AIError) as taken:
        tools.tool_workflow_create({'name': 'demo', 'workflow': _payload('mine')}, {})
    assert taken.value.key == 'ai.workflowNameTaken'
    assert _saved(wired, 'demo')['nodes'][0]['title'] == 'demo', 'the existing file is untouched'

    with pytest.raises(AIError) as invalid:
        tools.tool_workflow_create({'name': 'broken', 'workflow': {'nodes': [{'type': 'no-such-node'}]}}, {})
    assert invalid.value.key == 'ai.workflowDraftInvalid'
    assert wired.load('broken') is None, 'a refused draft never becomes a file'


def test_validate_checks_the_open_canvas_instead_of_a_params_less_echo(wired, monkeypatch):
    """`workflow_current` returns identity only; a model that validates that echo reported every
    node as missing a required field while the canvas passed the Run gate."""
    from ai import tools

    from services import active_workflow

    canvas_payload = _payload('canvas')
    echo = {
        'name': 'demo',
        'nodes': [
            {'id': node['id'], 'type': node['type'], 'title': node['title'], 'selected': False}
            for node in canvas_payload['nodes']
        ],
        'connections': canvas_payload['connections'],
    }
    monkeypatch.setattr(active_workflow, 'read', lambda: {'file': 'demo', 'draft': canvas_payload, 'dirty': False})
    answer = tools.tool_workflow_validate({'workflow': echo}, {})
    assert answer['ok'] is True, answer
    assert answer['source'] == 'canvas' and answer['file'] == 'demo'
    assert 'workflow_current' in answer['hint'], 'the substitution names why the body was ignored'

    # No page record (a fresh process) still recognises the echo by the file it names.
    monkeypatch.setattr(active_workflow, 'read', lambda: {})
    answer = tools.tool_workflow_validate({'workflow': echo}, {})
    assert answer['ok'] is True and answer['source'] == 'canvas'


def test_validate_names_a_saved_file_or_the_open_canvas_without_a_body(wired, monkeypatch):
    from ai import tools

    from services import active_workflow

    named = tools.tool_workflow_validate({'name': 'demo'}, {})
    assert named['ok'] is True and named['source'] == 'canvas' and named['file'] == 'demo'

    monkeypatch.setattr(active_workflow, 'read', lambda: {})
    with pytest.raises(AIError) as missing:
        tools.tool_workflow_validate({}, {})
    assert missing.value.key == 'ai.toolRefused'

    # A genuine draft keeps its own answer: a broken node is still reported.
    broken = tools.tool_workflow_validate({'workflow': {'nodes': [{'id': 'n1', 'type': 'no-such-node'}]}}, {})
    assert broken['ok'] is False and broken['source'] == 'payload'


def test_current_reports_the_canvas_state(wired, monkeypatch):
    """The assistant must tell an empty new canvas, an unsaved draft, an opened file and an
    opened-then-edited file apart — the four states the page reports."""
    from ai import tools

    from services import active_workflow

    monkeypatch.setattr(
        active_workflow,
        'read',
        lambda: {
            'file': 'demo',
            'name': 'demo',
            'dirty': True,
            'state': 'edited',
            'selected_node': 'upload-1',
            'draft': _payload('draft'),
        },
    )
    row = tools.tool_workflow_current({}, {})
    assert row['state'] == 'edited'
    assert row['file'] == 'demo' and row['dirty'] is True
    assert row['selected_node'] == 'upload-1'
    assert row['nodes'][0]['id'] == 'upload-1'

    # A record written before the state field existed still answers from file + dirty.
    monkeypatch.setattr(active_workflow, 'read', lambda: {'file': 'demo', 'dirty': False, 'draft': _payload()})
    assert tools.tool_workflow_current({}, {})['state'] == 'opened'


def test_current_names_the_other_live_windows(wired, monkeypatch):
    """Several pages can report. The focused canvas is the answer, but the record also says which
    other window has a canvas open — answering with the empty focused one alone is what made a
    workflow on screen read as “没有打开的文件”."""
    from ai import tools

    from services import active_workflow

    monkeypatch.setattr(
        active_workflow,
        'read',
        lambda: {
            'file': '',
            'dirty': False,
            'state': 'new',
            'draft': {'nodes': []},
            'others': [{'file': '甲流程', 'name': '甲流程', 'state': 'opened', 'dirty': False, 'nodes': 13}],
        },
    )
    row = tools.tool_workflow_current({}, {})
    assert row['state'] == 'new'
    assert row['other_canvases'] == [
        {'file': '甲流程', 'name': '甲流程', 'state': 'opened', 'dirty': False, 'nodes': 13}
    ]

    # One canvas, one answer: no empty "other windows" list to confuse the reader.
    monkeypatch.setattr(
        active_workflow,
        'read',
        lambda: {'file': '甲流程', 'dirty': False, 'state': 'opened', 'draft': _payload()},
    )
    assert 'other_canvases' not in tools.tool_workflow_current({}, {})


def test_update_replaces_the_same_file_only_after_validation(wired):
    from ai import tools

    payload = _payload('changed')
    result = tools.tool_workflow_update({'name': 'demo', 'workflow': payload}, {})
    assert result['ok'] is True and result['name'] == 'demo'
    assert _saved(wired, 'demo')['nodes'][0]['title'] == 'changed'
    with pytest.raises(AIError) as invalid:
        tools.tool_workflow_update({'name': 'demo', 'workflow': {'nodes': [{'type': 'no-such-node'}]}}, {})
    assert invalid.value.key == 'ai.workflowDraftInvalid'
    # The refused draft did not touch the good file.
    assert _saved(wired, 'demo')['nodes'][0]['title'] == 'changed'


def test_rename_never_overwrites_and_delete_removes(wired):
    from ai import tools

    wired.save('other', _payload('other'))
    with pytest.raises(AIError) as taken:
        tools.tool_workflow_rename({'name': 'demo', 'new_name': 'other'}, {})
    assert taken.value.key == 'ai.workflowNameTaken'
    renamed = tools.tool_workflow_rename({'name': 'demo', 'new_name': 'renamed'}, {})
    assert renamed == {'ok': True, 'previous': 'demo', 'name': 'renamed'}
    assert wired.load('renamed')['name'] == 'renamed'
    deleted = tools.tool_workflow_delete({'name': 'renamed'}, {})
    assert deleted['ok'] is True and wired.load('renamed') is None


def test_export_writes_a_named_bundle_into_the_export_directory(wired, monkeypatch):
    from ai import tools

    import services.exports.writer as writer
    import services.workflows.bundle as bundle

    seen = {}

    def fake_save(export_dir, filename, data):
        seen.update({'dir': export_dir, 'filename': filename, 'bytes': data})
        return {'name': filename, 'path': export_dir + '/' + filename, 'size': len(data)}

    monkeypatch.setattr(bundle, 'build_bundle', lambda names, workflow_manager=None: (b'zip-bytes', 'proj.zip', []))
    monkeypatch.setattr(writer, 'save_bytes', fake_save)
    result = tools.tool_workflow_export({'name': 'demo'}, {})
    assert result['ok'] is True and result['export'] == 'proj.zip'
    assert seen['filename'] == 'proj.zip' and seen['bytes'] == b'zip-bytes'


def test_workflow_run_uses_the_scheduled_start_path(wired, monkeypatch):
    from ai import tools

    import engine.run_schedule as schedule

    calls = []

    def fake_start(task, manual):
        calls.append((task, manual))
        return {'ok': True, 'queued': False, 'run_id': 'r_1'}

    monkeypatch.setattr(schedule, 'start_scheduled_run', fake_start)
    result = tools.tool_workflow_run({'name': 'demo'}, {})
    assert result['run_id'] == 'r_1' and result['queued'] is False
    assert calls[0][0]['workflow'] == 'demo' and calls[0][1] is True


def test_workflow_run_refusal_is_named(wired, monkeypatch):
    from ai import tools

    import engine.run_schedule as schedule

    monkeypatch.setattr(
        schedule,
        'start_scheduled_run',
        lambda task, manual: {'ok': False, 'error': 'needs a login'},
    )
    with pytest.raises(AIError) as refused:
        tools.tool_workflow_run({'name': 'demo'}, {})
    assert refused.value.key == 'ai.workflowRunFailed'
    assert 'needs a login' in refused.value.params['detail']


def test_workflow_stop_delegates_to_the_run_service(monkeypatch):
    from ai import tools

    import engine.run as run_engine

    seen = []

    def fake_stop():
        seen.append(True)
        return {'status': 200, 'body': {'ok': True, 'browsers': 1, 'records': ['r_1']}}

    monkeypatch.setattr(run_engine, 'stop_run', fake_stop)
    result = tools.tool_workflow_stop({}, {})
    assert seen == [True]
    assert result == {'ok': True, 'browsers': 1, 'records': ['r_1']}


def test_export_list_and_delete_use_the_export_service():
    from ai import tools
    from runtime import paths

    from services.exports.groups import MANUAL_GROUP, ensure_group

    folder = ensure_group(paths.active().export_dir, MANUAL_GROUP)
    with open(os.path.join(folder, 'chart.png'), 'wb') as handle:
        handle.write(b'x')
    listed = tools.tool_export_list({}, {})
    manual = next(group for group in listed['groups'] if group['id'] == MANUAL_GROUP)
    assert 'chart.png' in manual['files']
    deleted = tools.tool_export_delete({'name': 'chart.png'}, {})
    assert deleted['deleted'] == 'chart.png'
    assert not os.path.exists(os.path.join(folder, 'chart.png'))
