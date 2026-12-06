"""The ACP transport and one runtime turn, driven by a scripted child (no real CLI).

The child speaks exactly the frames the real agents send: initialize, session/new, streamed text
and thinking, a tool call, a permission request, an auth refusal and a cancel. The tests hold the
turn to the product's contract — the panel's event names, one answer per permission request, and a
refusal by name — instead of to any one vendor's ordering.
"""

import sys
from pathlib import Path

import pytest
from ai.agents import turn
from ai.agents.acp import AcpConnection
from ai.agents.spec import RuntimeSpec
from ai.errors import AIError

pytestmark = pytest.mark.unit

CHILD = r"""
import json, os, sys

SCENARIO = os.environ.get('FAKE_SCENARIO', 'basic')
session = 'ses_fake'
prompt_id = None

def send(payload):
    sys.stdout.write(json.dumps(payload) + '\n')
    sys.stdout.flush()

def update(name, **fields):
    send({'jsonrpc': '2.0', 'method': 'session/update',
          'params': {'sessionId': session, 'update': {'sessionUpdate': name, **fields}}})

def finish(stop='end_turn'):
    global prompt_id
    if prompt_id is None:
        return
    send({'jsonrpc': '2.0', 'id': prompt_id, 'result': {
        'stopReason': stop,
        'usage': {'inputTokens': 11, 'outputTokens': 7, 'totalTokens': 18, 'thoughtTokens': 2}}})
    prompt_id = None

for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    msg = json.loads(line)
    method = msg.get('method')
    rid = msg.get('id')
    if method == 'initialize':
        send({'jsonrpc': '2.0', 'id': rid, 'result': {'protocolVersion': 1,
              'agentCapabilities': {'loadSession': False}}})
    elif method == 'session/new':
        if SCENARIO == 'auth':
            send({'jsonrpc': '2.0', 'id': rid, 'error': {'code': -32000,
                  'message': 'Authentication required', 'data': {'category': 'auth'}}})
            continue
        send({'jsonrpc': '2.0', 'id': rid, 'result': {'sessionId': session, 'configOptions': [
            {'id': 'model', 'name': 'Model', 'type': 'select', 'currentValue': 'fake-1',
             'options': [{'value': 'fake-1', 'name': 'Fake One'}]}]}})
    elif method == 'session/set_config_option':
        send({'jsonrpc': '2.0', 'id': rid, 'result': {}})
    elif method == 'session/prompt':
        prompt_id = rid
        if SCENARIO == 'basic':
            update('agent_thought_chunk', content={'type': 'text', 'text': 'pondering'})
            update('agent_message_chunk', content={'type': 'text', 'text': 'hello '})
            update('agent_message_chunk', content={'type': 'text', 'text': 'world'})
            update('tool_call', toolCallId='t1', title='Read a file', kind='read',
                   status='in_progress', rawInput={'path': 'a.txt'})
            update('tool_call_update', toolCallId='t1', status='completed',
                   content=[{'type': 'content', 'content': {'type': 'text', 'text': 'file body'}}])
            finish()
        elif SCENARIO == 'permission':
            send({'jsonrpc': '2.0', 'id': 900, 'method': 'session/request_permission', 'params': {
                'sessionId': session,
                'toolCall': {'toolCallId': 't2', 'kind': os.environ.get('FAKE_KIND', 'read'),
                             'locations': [{'path': os.environ.get('FAKE_LOCATION', '')}]},
                'options': [
                    {'optionId': 'allow_once', 'kind': 'allow_once', 'name': 'Allow'},
                    {'optionId': 'reject_once', 'kind': 'reject_once', 'name': 'Reject'}]}})
        elif SCENARIO == 'cancel':
            update('agent_message_chunk', content={'type': 'text', 'text': 'tick'})
    elif method == 'session/cancel':
        finish('cancelled')
    elif rid == 900:
        outcome = (msg.get('result') or {}).get('outcome') or {}
        chosen = str(outcome.get('optionId') or outcome.get('outcome') or '')
        update('agent_message_chunk', content={'type': 'text', 'text': 'selected:' + chosen})
        finish()
"""


def _spec(tmp_path: Path, scenario: str = 'basic', extra_env: dict | None = None) -> RuntimeSpec:
    child = tmp_path / 'child.py'
    child.write_text(CHILD, encoding='utf-8')
    env = {'FAKE_SCENARIO': scenario, **(extra_env or {})}
    return RuntimeSpec(
        id='fake',
        label_key='ai.runtime.fake',
        notes_key='',
        command=sys.executable,
        args=(str(child),),
        scope_env={'read': env, 'project': env, 'full': env},
    )


def _cwd(tmp_path: Path) -> str:
    root = tmp_path / 'project'
    root.mkdir(exist_ok=True)
    return str(root)


def test_one_control_request_answers_with_its_own_id(tmp_path):
    spec = _spec(tmp_path)
    conn = AcpConnection([sys.executable, *spec.args], _cwd(tmp_path))
    try:
        conn.start()
        ready = conn.call('initialize', {'protocolVersion': 1, 'clientCapabilities': {}})
    finally:
        conn.close()
    assert ready['protocolVersion'] == 1
    assert ready['agentCapabilities']['loadSession'] is False


def test_a_turn_streams_the_panels_own_event_names(tmp_path):
    events = list(
        turn.run(
            spec=_spec(tmp_path),
            scope='read',
            cwd=_cwd(tmp_path),
            prompt=[{'type': 'text', 'text': 'hi'}],
        )
    )
    kinds = [event['type'] for event in events]
    assert kinds == ['thinking', 'text', 'text', 'tool_start', 'tool_result', 'usage'], kinds
    text = ''.join(event['text'] for event in events if event['type'] == 'text')
    assert text == 'hello world'
    started = next(event for event in events if event['type'] == 'tool_start')
    assert started['call_id'] == 't1' and started['arguments'] == {'path': 'a.txt'}
    result = next(event for event in events if event['type'] == 'tool_result')
    assert result['ok'] is True and 'file body' in result['content']
    usage = next(event for event in events if event['type'] == 'usage')['usage']
    assert usage['prompt_tokens'] == 11 and usage['completion_tokens'] == 7


def test_read_scope_refuses_an_edit_request(tmp_path):
    root = _cwd(tmp_path)
    target = str(Path(root) / 'inside.txt')
    spec = _spec(tmp_path, 'permission', {'FAKE_KIND': 'edit', 'FAKE_LOCATION': target})
    events = list(turn.run(spec=spec, scope='read', cwd=root, prompt=[{'type': 'text', 'text': 'go'}]))
    text = ''.join(event.get('text', '') for event in events if event['type'] == 'text')
    assert 'selected:reject_once' in text


def test_project_scope_allows_an_edit_inside_the_project(tmp_path):
    root = _cwd(tmp_path)
    target = str(Path(root) / 'inside.txt')
    spec = _spec(tmp_path, 'permission', {'FAKE_KIND': 'edit', 'FAKE_LOCATION': target})
    events = list(turn.run(spec=spec, scope='project', cwd=root, prompt=[{'type': 'text', 'text': 'go'}]))
    text = ''.join(event.get('text', '') for event in events if event['type'] == 'text')
    assert 'selected:allow_once' in text


def test_project_scope_refuses_an_edit_outside_the_project(tmp_path):
    root = _cwd(tmp_path)
    outside = str(tmp_path / 'elsewhere' / 'x.txt')
    spec = _spec(tmp_path, 'permission', {'FAKE_KIND': 'edit', 'FAKE_LOCATION': outside})
    events = list(turn.run(spec=spec, scope='project', cwd=root, prompt=[{'type': 'text', 'text': 'go'}]))
    text = ''.join(event.get('text', '') for event in events if event['type'] == 'text')
    assert 'selected:reject_once' in text


def test_cancel_sends_session_cancel_and_ends_without_an_error(tmp_path):
    import threading

    cancel = threading.Event()
    events = []
    stream = turn.run(
        spec=_spec(tmp_path, 'cancel'),
        scope='read',
        cwd=_cwd(tmp_path),
        prompt=[{'type': 'text', 'text': 'count'}],
        cancel=cancel,
    )
    for event in stream:
        events.append(event)
        cancel.set()
    kinds = [event['type'] for event in events]
    assert 'error' not in kinds
    assert 'paused' not in kinds  # the client asked, so the runner's stop path owns the pause


def test_an_unauthenticated_runtime_is_refused_by_name(tmp_path):
    with pytest.raises(AIError) as raised:
        list(
            turn.run(
                spec=_spec(tmp_path, 'auth'), scope='read', cwd=_cwd(tmp_path), prompt=[{'type': 'text', 'text': 'x'}]
            )
        )
    assert raised.value.key == 'ai.runtimeAuth'


def test_a_missing_binary_is_refused_before_a_process_starts(tmp_path):
    spec = RuntimeSpec(id='ghost', label_key='', notes_key='', command='definitely-not-a-real-cli-xyz')
    with pytest.raises(AIError) as raised:
        list(turn.run(spec=spec, scope='read', cwd=_cwd(tmp_path), prompt=[{'type': 'text', 'text': 'x'}]))
    assert raised.value.key == 'ai.runtimeMissing'


def test_a_closed_child_is_reaped(tmp_path):
    spec = _spec(tmp_path)
    conn = AcpConnection([sys.executable, *spec.args], _cwd(tmp_path))
    conn.start()
    conn.call('initialize', {'protocolVersion': 1, 'clientCapabilities': {}})
    conn.close()
    assert conn.proc.poll() is not None or not conn.proc.pid
