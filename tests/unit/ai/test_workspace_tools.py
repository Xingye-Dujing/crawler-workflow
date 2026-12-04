"""The machine's own two verbs: import a local table, run one whitelisted program without a shell."""

from __future__ import annotations

import sys

import pytest
from ai.errors import AIError

pytestmark = pytest.mark.unit


def test_a_local_csv_becomes_a_dataset(tmp_path):
    from ai.tools import workspace as tools
    from runtime import stores

    source = tmp_path / 'notes.csv'
    source.write_text('text,n\n第一行,1\n第二行,2\n', encoding='utf-8')
    got = tools.tool_workspace_import({'path': str(source)}, {})

    assert got['rows'] == 2 and got['columns'] == ['text', 'n']
    frame = stores.get_dataset_store().get(got['dataset_id'])
    assert frame is not None and len(frame) == 2, 'the import is durable, not a preview'


def test_an_unsupported_file_is_refused_by_name(tmp_path):
    from ai.tools import workspace as tools

    source = tmp_path / 'paper.pdf'
    source.write_bytes(b'%PDF-1.4')
    with pytest.raises(AIError) as refused:
        tools.tool_workspace_import({'path': str(source)}, {})
    assert refused.value.key == 'ai.workspaceUnsupported'


def test_a_missing_path_is_named_not_guessed(tmp_path):
    from ai.tools import workspace as tools

    with pytest.raises(AIError) as refused:
        tools.tool_workspace_import({'path': str(tmp_path / 'nope.csv')}, {})
    assert refused.value.key == 'ai.workspaceNotFile'


def test_only_an_allowlisted_program_runs():
    from ai import workspace

    with pytest.raises(AIError) as refused:
        workspace.run_command('definitely-not-a-program --version')
    assert refused.value.key == 'ai.commandNotAllowed'
    assert refused.value.params.get('name') == 'definitely-not-a-program'


@pytest.mark.parametrize('command', ['echo hi > out.txt', 'git status | head', 'ls && rm x', 'echo `whoami`'])
def test_a_shell_character_is_refused(command):
    from ai import workspace

    with pytest.raises(AIError) as refused:
        workspace.run_command(command)
    assert refused.value.key == 'ai.commandShell'


def test_a_whitelisted_program_answers_with_its_exit_code_and_streams():
    from ai import workspace

    program = sys.executable
    got = workspace.run_command(f'"{program}" -c "import sys; print(\'out\'); print(\'err\', file=sys.stderr)"')

    assert got['exit_code'] == 0 and got['ok'] is True
    assert got['stdout'].strip() == 'out' and got['stderr'].strip() == 'err'
    assert got['timed_out'] is False and got['cancelled'] is False


def test_a_nonzero_exit_is_an_answer_not_a_raise():
    from ai import workspace

    got = workspace.run_command(f'"{sys.executable}" -c "raise SystemExit(3)"')
    assert got['exit_code'] == 3 and got['ok'] is False


def test_a_slow_command_times_out():
    from ai import workspace

    got = workspace.run_command(f'"{sys.executable}" -c "import time; time.sleep(30)"', timeout=1)
    assert got['timed_out'] is True and got['exit_code'] is not None


def test_an_already_stopping_turn_cancels_the_program():
    import threading

    from ai import workspace

    cancel = threading.Event()
    cancel.set()
    got = workspace.run_command(f'"{sys.executable}" -c "import time; time.sleep(30)"', timeout=30, cancel_event=cancel)
    assert got['cancelled'] is True


def test_the_operation_says_out_loud_that_it_leaves_the_machine():
    from capabilities_kernel import operations
    from surfaces import tool_operations

    tool_operations.register_tool_operations()
    command = operations.get('run.cmd')
    assert command is not None and command.annotations['openWorldHint'] is True
    assert commands_permission(command) == 'exec:command'


def commands_permission(operation) -> str:
    return str(operation.permissions[0] if operation.permissions else '')
