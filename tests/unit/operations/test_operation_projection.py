"""The operation registry's text projections: fresh, complete, and quoting the declaration.

The HTTP document, the typed stubs and the skill pages are generated from the same registry the
MCP server and the CLI read. A committed copy that no longer matches is worse than none — it is a
document that still looks authoritative after an argument moved — so the first test here is the
freshness gate ``tools/gen_operations.py --check`` also runs.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
from capabilities_kernel import operations

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[3]
if str(REPO / 'tools') not in sys.path:
    sys.path.insert(0, str(REPO / 'tools'))


@pytest.fixture(autouse=True)
def _registered():
    from surfaces import register_all

    register_all()


def _spec():
    from surfaces import spec

    return spec


class TestThePagesAreCurrent:
    def test_the_committed_pages_match_the_registry(self):
        import gen_operations

        assert gen_operations.check() == [], 'run `python tools/gen_operations.py` and commit the result'

    def test_every_group_has_guidance_and_no_stale_entry(self):
        groups = {operation.group for operation in operations.all_operations()}
        guidance = {group: value for group, value in _spec().GROUP_GUIDANCE.items() if group in groups}
        assert groups - set(guidance) == set(), 'a new operation group needs a when-to-use paragraph'
        assert set(_spec().GROUP_GUIDANCE) - groups == set(), 'remove guidance for a group that is gone'


class TestTheOpenApiDocument:
    def test_it_is_openapi_31_with_one_post_per_public_operation(self):
        document = _spec().openapi()
        assert document['openapi'] == '3.1.0'
        expected = {
            f'/api/operations/{operation.group}/{operation.verb}'
            for operation in operations.all_operations()
            if 'openapi' in operation.surface
        }
        offered = {path for path, item in document['paths'].items() if 'post' in item}
        assert offered == expected

    def test_an_operation_schema_is_the_same_object_the_mcp_tool_declares(self):
        document = _spec().openapi()
        for operation in operations.all_operations():
            if 'openapi' not in operation.surface:
                continue
            post = document['paths'][f'/api/operations/{operation.group}/{operation.verb}']['post']
            assert post['operationId'] == operation.id
            assert post['requestBody']['content']['application/json']['schema'] == operation.tool()['inputSchema']
            assert post['x-cixi-approval'] is operation.approval
            assert post['x-cixi-errors'] == list(operation.errors)

    def test_an_approval_operation_says_what_consent_it_needs(self):
        document = _spec().openapi()
        for operation in operations.all_operations():
            if 'openapi' not in operation.surface or not operation.approval:
                continue
            post = document['paths'][f'/api/operations/{operation.group}/{operation.verb}']['post']
            assert 'approval.required' in post['description'], operation.id

    def test_the_document_is_served_from_the_registry_not_a_committed_copy(self):
        """The API route renders ``spec.openapi()``; only readers get the committed JSON."""
        source = (REPO / 'backend' / 'api' / 'operations.py').read_text(encoding='utf-8')
        assert 'spec.openapi()' in source
        committed = json.loads((REPO / 'docs' / 'operations' / 'openapi.json').read_text(encoding='utf-8'))
        assert committed['openapi'] == '3.1.0'


class TestTheTypedStubs:
    def test_the_python_stub_names_every_operation_and_its_required_fields(self):
        stub = _spec().python_stub()
        for operation in operations.all_operations():
            assert operation.id in stub
            for name in operation.input_schema.get('required') or ():
                assert re.search(rf'^\s+{re.escape(name)}: Required\[', stub, re.M), (operation.id, name)

    def test_the_typescript_stub_is_valid_shaped_text(self):
        declaration = _spec().typescript()
        for operation in operations.all_operations():
            assert f"'{operation.id}'" in declaration
            assert f'export interface {_spec()._class_name(operation.id)[:-4]}Args' in declaration
        assert declaration.count('{') == declaration.count('}'), 'unbalanced interface braces'


class TestTheSkillPages:
    def test_each_page_names_every_operation_in_its_group_and_how_to_call_it(self):
        pages = _spec().skill_files()
        for group, markdown in pages.items():
            rows = [operation for operation in operations.all_operations() if operation.group == group]
            assert f'name: cixi-{group}' in markdown, group
            for operation in rows:
                assert f'`{operation.id}`' in markdown, (group, operation.id)
                # The tool line exists only where the operation is actually projected onto MCP.
                tool = f'`{operation.id.replace(".", "_")}`'
                assert (tool in markdown) is ('mcp' in operation.surface), (group, operation.id)
        assert set(pages) == {operation.group for operation in operations.all_operations()}

    def test_the_index_links_every_skill_and_document(self):
        index = _spec().docs_index()
        for group in _spec().skill_files():
            assert f'(skills/{group}.md)' in index
        for target in ('openapi.json', 'sdk/cixi_operations.pyi', 'sdk/cixi-operations.d.ts'):
            assert f'({target})' in index


class TestTheCoveragePage:
    def test_every_declared_capability_names_an_operation_that_reaches_it(self):
        rows = _spec().coverage()
        assert rows
        assert all(row['operations'] for row in rows), 'a capability with no operation is a gap, not a row'
        kinds = {row['kind'] for row in rows}
        assert {'node', 'operator', 'chart', 'platform', 'biblio', 'paper', 'report'} <= kinds

    def test_the_index_links_the_coverage_page(self):
        assert '(coverage.md)' in _spec().docs_index()
