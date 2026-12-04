"""The Python extension as agent tools: thin over the library/runtime, and gated by name."""

from __future__ import annotations

import json

import pytest
from ai.errors import AIError
from core.config import Config

pytestmark = pytest.mark.unit

SAMPLE = (
    'import json, os\n'
    "rows = [json.loads(line) for line in open(os.environ['CIXI_INPUT'], encoding='utf-8')]\n"
    "with open(os.environ['CIXI_OUTPUT'], 'w', encoding='utf-8') as out:\n"
    '    for row in rows:\n'
    "        out.write(json.dumps({'text': row['text'].upper()}, ensure_ascii=False) + '\\n')\n"
)


def _save(script_id: str = 'probe_upper', name: str = 'Probe upper') -> dict:
    from ai.tools import python as tools

    from services import python_scripts as library

    library.save_script({'id': script_id, 'name': name, 'code': SAMPLE, 'description': 'upper the text'})
    return tools


def test_the_library_lists_metadata_without_bodies():
    tools = _save()
    got = tools.tool_python_scripts({}, {})
    row = next(item for item in got['scripts'] if item['id'] == 'probe_upper')
    assert row['name'] == 'Probe upper' and row['description'] == 'upper the text'
    assert 'code' not in row, 'the listing is the index, not the source'


def test_one_script_is_read_in_full():
    tools = _save()
    got = tools.tool_python_script({'script_id': 'probe_upper'}, {})
    assert got['script']['code'] == SAMPLE and got['truncated'] is False
    # A name resolves too; an unknown reference is refused by name.
    assert tools.tool_python_script({'script_id': 'Probe upper'}, {})['script']['id'] == 'probe_upper'
    with pytest.raises(AIError) as refused:
        tools.tool_python_script({'script_id': 'nope'}, {})
    assert refused.value.key == 'ai.pythonUnknown'


def test_saving_needs_the_machine_administrator(monkeypatch):
    from ai.tools import python as tools
    from runtime import policy

    monkeypatch.setattr(policy, 'may_administer_machine', lambda: False)
    with pytest.raises(AIError) as refused:
        tools.tool_python_save_script({'id': 'x_script', 'name': 'X', 'code': 'print(1)'}, {})
    assert refused.value.key == policy.machine_refusal_key()


def test_a_hosted_deployment_refuses_every_python_tool(monkeypatch):
    from ai.tools import python as tools

    monkeypatch.setattr(Config, 'CLOUD_MODE', True)
    calls = (
        (tools.tool_python_scripts, {}),
        (tools.tool_python_script, {'script_id': 'x'}),
        (tools.tool_python_save_script, {'id': 'x', 'name': 'X', 'code': 'print(1)'}),
        (tools.tool_python_run, {'script_id': 'x'}),
        (tools.tool_python_files, {}),
        (tools.tool_python_read, {'name': 'a.csv'}),
        (tools.tool_python_write, {'name': 'a.csv', 'content': 'x'}),
    )
    for handler, args in calls:
        with pytest.raises(AIError) as refused:
            handler(args, {})
        assert refused.value.key == 'ai.pythonCloud', handler.__name__


def test_workspace_files_round_trip():
    from ai.tools import python as tools

    written = tools.tool_python_write({'name': 'notes.csv', 'content': 'a\n1\n'}, {})
    assert written['ok'] is True
    listed = tools.tool_python_files({}, {})
    assert any(str(row.get('name') or row.get('path') or '').endswith('notes.csv') for row in listed['files'])
    read = tools.tool_python_read({'name': 'notes.csv'}, {})
    assert '1' in json.dumps(read, ensure_ascii=False)


def test_a_run_answers_a_bounded_sample(monkeypatch):
    from ai.tools import python as tools

    from services import python_runtime

    if not python_runtime.interpreter()['available']:
        pytest.skip('no Python interpreter on this machine for the script runtime')
    # Running code is the user's switch; this test is about the ANSWER's shape, not the gate.
    monkeypatch.setattr(python_runtime, 'get_setting', lambda key: True)

    _save()
    rows = [{'text': f'row-{index}'} for index in range(10)]
    got = tools.tool_python_run({'script_id': 'probe_upper', 'rows': rows, 'max_rows': 3}, {})
    assert got['columns'] == ['text']
    assert got['row_count'] == 3 and got['sample'][0]['text'] == 'ROW-0'
    assert got['truncated'] is True, 'more rows were produced than the answer may carry'
    assert got['stderr'] == '' and got['duration_ms'] >= 0


def test_running_an_unknown_script_is_refused_before_it_spawns():
    from ai.tools import python as tools

    with pytest.raises(AIError) as refused:
        tools.tool_python_run({'script_id': 'nope'}, {})
    assert refused.value.key == 'ai.pythonUnknown'
