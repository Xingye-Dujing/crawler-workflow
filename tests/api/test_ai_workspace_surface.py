"""The framework-backed surface through the real app: one bootstrap answer the panel can read."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.api


def test_the_workspace_bootstrap_answers_in_the_real_app(client, monkeypatch):
    # Bootstrap also refreshes the providers that publish their catalogue; that read is a network
    # call a fast test must not make, and its own cases live beside the harness reads.
    from ai_host.harness import reads

    monkeypatch.setattr(reads.WorkspaceReads, '_adopt_live_models', lambda self: None)
    response = client.get('/api/ai/ws/bootstrap')
    assert response.status_code == 200, response.get_data(as_text=True)
    data = response.get_json()
    assert data['ok'] is True
    assert isinstance(data['providers'], list) and data['providers']
    assert isinstance(data['skills'], list)
    assert isinstance(data['conversations'], list)
    assert data.get('account'), 'the panel must know which account a stored conversation belongs to'
    # The studio editor offers the sources and tools the server accepts, never a browser-side list.
    from ai.skills import CONTEXT_SOURCES

    assert set(data['context_sources']) == set(CONTEXT_SOURCES)
    assert isinstance(data['tools'], list) and data['tools']
    # A card asks which kinds the server can describe instead of keeping its own list.
    from ai import previews

    assert set(data['preview_kinds']) == set(previews.registered_kinds())


def test_a_missing_provider_key_refuses_before_the_sse_opens(client):
    """A keyless paid provider used to raise while the response generator ran, which is a 500."""
    response = client.post(
        '/api/ai/ws/chat',
        json={'text': 'hi', 'provider': 'deepseek', 'model': 'deepseek-flash', 'stream': True},
    )
    assert response.status_code == 400
    payload = response.get_json()
    assert payload['ok'] is False
    assert payload['key'] == 'ai.keyMissing'


def test_the_answer_route_asks_the_stored_provider_for_the_key(client):
    """A card's answer resumes the turn, which calls the provider again.

    The panel used to send that body without the key, so the provider answered 401 under the started
    stream; the same key worked on the next message and the failure read as "the key is invalid".
    """
    created = client.post('/api/ai/ws/conversations', json={'provider': 'deepseek', 'model': 'deepseek-chat'})
    conversation = created.get_json()['conversation']['id']
    response = client.post(
        '/api/ai/ws/answer',
        json={'conversation_id': conversation, 'call_id': 'q1', 'answers': {}},
    )
    assert response.status_code == 400, response.get_data(as_text=True)
    payload = response.get_json()
    assert payload['ok'] is False and payload['key'] == 'ai.keyMissing'


def test_answering_a_conversation_that_is_gone_is_a_404(client):
    """A card from a deleted chat used to build a service with a blank provider and answer 500."""
    response = client.post(
        '/api/ai/ws/answer',
        json={'conversation_id': 'conv_missing', 'call_id': 'q1', 'answers': {}},
    )
    assert response.status_code == 404, response.get_data(as_text=True)
    assert response.get_json()['key'] == 'conversation.unknown'


def test_an_invalid_skill_id_is_a_named_400(client):
    response = client.post('/api/ai/ws/skills', json={'id': 'Not Valid', 'prompt': 'x'})
    assert response.status_code == 400, response.get_data(as_text=True)
    assert response.get_json()['key'] == 'skill.idInvalid'


def test_a_monitor_with_no_console_needle_is_a_named_400(client):
    response = client.post('/api/ai/ws/monitors', json={'spec': {'events': ['run.log']}})
    assert response.status_code == 400, response.get_data(as_text=True)
    assert response.get_json()['key'] == 'ai.monitorNeedle'


def test_the_reference_picker_answers_under_the_wire_key_the_panel_reads(client):
    response = client.get('/api/ai/ws/references')
    assert response.status_code == 200, response.get_data(as_text=True)
    data = response.get_json()
    assert data['ok'] is True
    assert isinstance(data['references'], list)
    assert any(row['kind'] == 'capability' for row in data['references'])


def test_the_recipe_catalogue_is_served_with_the_declared_steps(client):
    response = client.get('/api/ai/ws/recipes')
    assert response.status_code == 200, response.get_data(as_text=True)
    data = response.get_json()
    recipes = {row['id']: row for row in data['recipes']}
    assert set(recipes) == {'workflow_build', 'dataset_answer'}
    assert [step['tool'] for step in recipes['workflow_build']['steps']][:2] == ['workflow_schema', 'present_artifact']


def test_the_chat_body_maps_the_composer_switches(client, monkeypatch):
    """The panel's 深度思考 / 联网搜索 / 模式 switches are read into the request, not dropped."""
    from ai_host.manager import WorkspaceManager

    captured = {}

    class FakeWorkspace:
        def ask(self, request):
            captured['request'] = request
            return iter([{'type': 'done'}])

    monkeypatch.setattr(WorkspaceManager, 'workspace', lambda self, account: FakeWorkspace())
    response = client.post(
        '/api/ai/ws/chat',
        json={'text': '你好', 'stream': False, 'thinking': True, 'web_search': 1, 'agent_mode': 'plan'},
    )
    assert response.status_code == 200, response.get_data(as_text=True)
    request = captured['request']
    assert request.thinking is True
    assert request.web_search is True, 'a client that sent 1 means on'
    assert request.agent_mode == 'plan'


def test_absent_switches_keep_the_declared_default(client, monkeypatch):
    from ai_host.manager import WorkspaceManager

    captured = {}

    class FakeWorkspace:
        def ask(self, request):
            captured['request'] = request
            return iter([{'type': 'done'}])

    monkeypatch.setattr(WorkspaceManager, 'workspace', lambda self, account: FakeWorkspace())
    response = client.post('/api/ai/ws/chat', json={'text': '你好', 'stream': False})
    assert response.status_code == 200
    request = captured['request']
    assert request.thinking is False and request.web_search is False
    assert request.agent_mode == 'build'


def test_a_missing_conversation_is_a_sentence_not_its_key(client):
    """The panel prints `error` verbatim; `_not_found` used to put the bare key there."""
    response = client.get('/api/ai/ws/conversations/conv_missing')
    assert response.status_code == 404
    payload = response.get_json()
    assert payload['key'] == 'conversation.unknown'
    assert payload['error'] != 'conversation.unknown', 'a catalogue entry is the sentence the reader sees'
    assert payload['error']


def test_a_bad_page_argument_does_not_crash_the_list(client):
    response = client.get('/api/ai/ws/conversations?limit=abc&offset=nope')
    assert response.status_code == 200, response.get_data(as_text=True)
    assert response.get_json()['ok'] is True


def test_the_workspace_state_is_read_per_conversation(client):
    """The folder panel shows the open chat's folder, so it must ask for that one."""
    created = client.post('/api/ai/ws/conversations', json={}).get_json()['conversation']
    answer = client.get(f'/api/ai/ws/workspace?conversation_id={created["id"]}')
    assert answer.status_code == 200, answer.get_data(as_text=True)
    state = answer.get_json()['workspace']
    assert state['conversation_id'] == created['id']
    assert state['folder_name'], 'the chip needs a name, not only the absolute path'
    assert 'folder' not in state, 'a chat is named by its label; its disk path stays on the server'
    assert state['workspace_kind'] == 'auto', 'the server classifies the folder; the panel must not guess'
    missing = client.get('/api/ai/ws/workspace?conversation_id=conv_missing')
    assert missing.status_code == 404
    assert missing.get_json()['key'] == 'conversation.unknown'
    # The account-level state (no conversation) is the picker's starting point and does carry one.
    account = client.get('/api/ai/ws/workspace').get_json()['workspace']
    assert 'folder' in account


def test_the_folder_walk_starts_at_the_conversations_own_folder(client, tmp_path):
    created = client.post('/api/ai/ws/conversations', json={}).get_json()['conversation']
    client.post(f'/api/ai/ws/conversations/{created["id"]}/workspace', json={'path': str(tmp_path)})
    answer = client.get('/api/ai/ws/workspace/browse?path=&conversation_id=' + created['id'])
    assert answer.status_code == 200, answer.get_data(as_text=True)
    listing = answer.get_json()
    assert listing['path'] == str(tmp_path), 'the picker opens where the chat already is'
    missing = client.get('/api/ai/ws/workspace/browse?conversation_id=conv_missing')
    assert missing.status_code == 404
    assert missing.get_json()['key'] == 'conversation.unknown'


def test_a_foreign_conversation_cannot_be_read_or_retargeted(client):
    """A conversation id is an addressing key, not an authorization: both folder routes ask."""
    from ai_host.manager import WorkspaceManager

    store = WorkspaceManager().workspace('default').store
    foreign = store.create_conversation('b1', 'B 的文件夹会话')
    store.patch_conversation(foreign['id'], 'b1', workspace_dir='/tmp/b1', workspace_label='b1-folder')
    for path in (
        f'/api/ai/ws/workspace?conversation_id={foreign["id"]}',
        f'/api/ai/ws/workspace/browse?conversation_id={foreign["id"]}',
    ):
        answer = client.get(path)
        assert answer.status_code == 404, (path, answer.get_data(as_text=True))
        assert answer.get_json()['key'] == 'conversation.unknown'
    own = client.post('/api/ai/ws/conversations', json={}).get_json()['conversation']
    for payload in ({'from_conversation': foreign['id']}, {'workspace_from': foreign['id']}):
        target = (
            f'/api/ai/ws/conversations/{own["id"]}/workspace'
            if 'from_conversation' in payload
            else '/api/ai/ws/conversations'
        )
        answer = client.post(target, json=payload)
        assert answer.status_code == 404, (target, answer.get_data(as_text=True))
    assert store.get_conversation(foreign['id'], 'b1')['workspace_label'] == 'b1-folder', 'untouched'


def test_binding_a_folder_returns_the_row_the_sidebar_groups(client, tmp_path):
    created = client.post('/api/ai/ws/conversations', json={}).get_json()['conversation']
    answer = client.post(f'/api/ai/ws/conversations/{created["id"]}/workspace', json={'path': str(tmp_path)})
    assert answer.status_code == 200, answer.get_data(as_text=True)
    payload = answer.get_json()
    assert payload['workspace']['folder_name'] == tmp_path.name
    assert 'folder' not in payload['workspace'], 'the binding answers a name, not the disk path'
    row = payload['conversation']
    assert row['workspace_label'] == tmp_path.name
    assert row['workspace_kind'] == 'folder'
    assert 'workspace_dir' not in row, 'the browser may name the folder, never carry its absolute path'
    state = client.get(f'/api/ai/ws/workspace?conversation_id={created["id"]}').get_json()['workspace']
    assert state['exists'] is True and state['configured'] is True
    assert state['workspace_kind'] == 'folder'


def test_a_new_chat_can_start_in_an_existing_chats_folder(client, tmp_path):
    """The folder header names a folder by a chat already in it; copying the binding is the move."""
    anchor = client.post('/api/ai/ws/conversations', json={}).get_json()['conversation']
    client.post(f'/api/ai/ws/conversations/{anchor["id"]}/workspace', json={'path': str(tmp_path)})
    created = client.post('/api/ai/ws/conversations', json={'workspace_from': anchor['id']})
    assert created.status_code == 200, created.get_data(as_text=True)
    row = created.get_json()['conversation']
    assert row['id'] != anchor['id']
    assert row['workspace_label'] == tmp_path.name
    assert row['workspace_kind'] == 'folder'
    assert 'workspace_dir' not in row
    missing = client.post('/api/ai/ws/conversations', json={'workspace_from': 'conv_missing'})
    assert missing.status_code == 404
    assert missing.get_json()['key'] == 'conversation.unknown'
    # A chat's own sandbox is not a folder: copying it would invent a group named after a chat id.
    own = client.post('/api/ai/ws/conversations', json={}).get_json()['conversation']
    assert own['workspace_kind'] == 'auto', 'an unbound chat gets its own sandbox folder for this case'
    sandbox = client.post('/api/ai/ws/conversations', json={'workspace_from': own['id']}).get_json()['conversation']
    assert sandbox['workspace_kind'] != 'folder'
    assert sandbox['workspace_label'] != own['id']


def test_a_chat_moves_into_the_folder_of_another_chat(client, tmp_path):
    first = client.post('/api/ai/ws/conversations', json={}).get_json()['conversation']
    client.post(f'/api/ai/ws/conversations/{first["id"]}/workspace', json={'path': str(tmp_path)})
    second = client.post('/api/ai/ws/conversations', json={}).get_json()['conversation']
    answer = client.post(
        f'/api/ai/ws/conversations/{second["id"]}/workspace',
        json={'from_conversation': first['id']},
    )
    assert answer.status_code == 200, answer.get_data(as_text=True)
    row = answer.get_json()['conversation']
    assert row['id'] == second['id']
    assert row['workspace_label'] == tmp_path.name
    listed = client.get('/api/ai/ws/conversations?limit=200').get_json()['conversations']
    moved = next(item for item in listed if item['id'] == second['id'])
    assert moved['workspace_label'] == tmp_path.name, 'the list agrees with the answer'
    # A source that is not this account's (or nothing) is refused before anything is written.
    refused = client.post(
        f'/api/ai/ws/conversations/{second["id"]}/workspace',
        json={'from_conversation': 'conv_missing'},
    )
    assert refused.status_code == 404
    assert refused.get_json()['key'] == 'conversation.unknown'


def test_deleting_a_conversation_stops_its_live_turn_first(client, monkeypatch):
    """A live turn belongs to this process, not to the rows: deleting the rows under it left the
    model call running with no conversation left to stop it."""
    from ai_host.manager import WorkspaceManager

    calls = []

    class FakeStore:
        def get_conversation(self, conversation_id, account):
            return {'id': conversation_id}

        def delete_conversation(self, conversation_id, account):
            calls.append(('delete', conversation_id))
            return True

    class FakeWorkspace:
        store = FakeStore()

        def stop(self, conversation_id):
            calls.append(('stop', conversation_id))
            return True

        def forget(self, conversation_id, account=''):
            calls.append(('forget', conversation_id))

    monkeypatch.setattr(WorkspaceManager, 'workspace', lambda self, account: FakeWorkspace())
    response = client.delete('/api/ai/ws/conversations/conv_live')
    assert response.status_code == 200, response.get_data(as_text=True)
    assert calls == [
        ('stop', 'conv_live'),
        ('delete', 'conv_live'),
        ('forget', 'conv_live'),
    ], 'the turn is stopped and its bookkeeping released before the rows go'


def test_a_turn_under_an_unknown_conversation_is_refused(client):
    """The store has no foreign key: accepting the id wrote a turn nobody could ever open."""
    response = client.post(
        '/api/ai/ws/chat',
        json={'text': 'hi', 'conversation_id': 'conv_missing', 'provider': 'deepseek', 'model': 'deepseek-flash'},
    )
    assert response.status_code == 400, response.get_data(as_text=True)
    payload = response.get_json()
    assert payload['ok'] is False
    assert payload['key'] == 'conversation.unknown'


def test_a_foreign_conversation_id_is_never_read_deleted_or_stopped(client):
    """The id is an addressing key, not an authorization.

    A conversation owned by another account must be a 404 on every id-addressed route, and the
    store must not delete its children when the account-scoped conversation row was not removed.
    """
    from ai_host.manager import WorkspaceManager

    store = WorkspaceManager().workspace('default').store
    foreign = store.create_conversation('b1', 'B 的会话')
    turn = store.create_turn('foreign-turn', foreign['id'], 'b1')
    store.append_message(foreign['id'], turn['id'], 'user', [{'type': 'text', 'text': '不能读我'}])

    for path in (
        f'/api/ai/ws/conversations/{foreign["id"]}/export?format=json',
        f'/api/ai/ws/conversations/{foreign["id"]}/export?format=html',
        f'/api/ai/ws/usage?conversation_id={foreign["id"]}',
    ):
        response = client.get(path)
        assert response.status_code == 404, (path, response.get_data(as_text=True))
    attempts = (
        client.delete(f'/api/ai/ws/conversations/{foreign["id"]}'),
        client.post('/api/ai/ws/stop', json={'conversation_id': foreign['id']}),
        client.post('/api/ai/ws/steer', json={'conversation_id': foreign['id'], 'text': '插话'}),
    )
    for response in attempts:
        assert response.status_code == 404, response.get_data(as_text=True)

    # The owner's transcript is intact: the store's account-scoped delete was the gate.
    assert store.get_conversation(foreign['id'], 'b1')
    assert [row['status'] for row in store.list_messages(foreign['id'])] == ['done']
    assert store.delete_conversation(foreign['id'], 'default') is False
    assert [row['status'] for row in store.list_messages(foreign['id'])] == ['done']
