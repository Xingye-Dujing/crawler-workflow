"""Operations are the public contract: structurally complete and projected without a second copy."""

from __future__ import annotations

import json

import pytest
from capabilities_kernel import operations

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _product_operations():
    from surfaces import product, tool_operations

    tool_operations.register_tool_operations()
    product.register_product_operations()


def test_every_registered_operation_is_structurally_complete():
    rows = operations.all_operations()
    assert rows, 'the product registered no operations'
    for operation in rows:
        assert operation.problems() == [], operation.id
        assert 'mcp' in operation.surface or 'cli' in operation.surface, operation.id
        assert operation.annotations, operation.id


def test_the_mcp_projection_carries_the_same_schema_and_annotations():
    for operation in operations.all_operations():
        tool = operation.tool()
        assert tool['name'] == operation.id.replace('.', '_')
        assert tool['description'] == operation.description
        assert tool['annotations'] == operation.annotations
        assert tool['outputSchema'] == (operation.output_schema or {'type': 'object'})
        if operation.dry_run:
            properties = tool['inputSchema']['properties']
            assert properties['dry_run'] == {'type': 'boolean', 'default': False}
            assert set(properties) == set(operation.input_schema.get('properties') or {}) | {'dry_run'}
        else:
            assert tool['inputSchema'] == operation.input_schema


def test_a_malformed_declaration_names_each_problem():
    from capabilities_kernel.operations import Operation

    bad = Operation(
        id='Bad Id',
        title='',
        description='',
        input_schema={'type': 'array'},
        handler=None,
        surface=('nowhere',),
    )
    problems = bad.problems()
    assert any('id must be group.verb' in item for item in problems)
    assert any('input_schema' in item for item in problems)
    assert any('handler' in item for item in problems)
    assert any('surface' in item for item in problems)


def test_the_cli_catalog_is_generated_from_the_registry(capsys):
    from surfaces import cli

    assert cli.main(['ops', '--json']) == 0
    rows = json.loads(capsys.readouterr().out)
    ids = {row['id'] for row in rows}
    assert {'capability.list', 'dataset.preview', 'workflow.validate', 'run.status', 'run.log'} <= ids


def test_the_cli_reads_a_json_file_for_an_object_argument(tmp_path, capsys):
    from surfaces import cli

    workflow = tmp_path / 'workflow.json'
    workflow.write_text(
        json.dumps({'nodes': [{'id': 'n1', 'type': 'visualize', 'params': {'chart_type': 'nope'}}], 'connections': []}),
        encoding='utf-8',
    )
    assert cli.main(['workflow', 'validate', '--workflow', f'@{workflow}', '--json']) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['ok'] is False
    assert result['engine'], 'an invalid chart type must be refused by the engine gate'


def test_a_named_refusal_is_the_cli_exit_code_and_sentence(capsys):
    from surfaces import cli

    assert cli.main(['dataset', 'preview', 'no-such-dataset', '--json']) == 3
    captured = capsys.readouterr()
    assert captured.out == ''
    assert 'dataset.unknown' in captured.err
