"""Every built-in panel's cross-registry references resolve, and its permission list is exact.

The kernel manifest checks structure only (it loads before the product exists). This gate is the
other half: register every operation once, then prove that each panel's resources are read-only,
its actions are not, its tools/skills/previews/tool cards exist, and the permissions it declares
are exactly the union of what those operations require. A panel that under-declares a permission
would reach an operation its declaration never admitted.
"""

from __future__ import annotations

import pytest
from capabilities_kernel import operations, panel

pytestmark = pytest.mark.unit


@pytest.fixture(scope='module', autouse=True)
def _registered():
    from surfaces import register_all

    register_all()


def test_every_declared_operation_exists_and_has_the_declared_kind():
    for manifest in panel.manifests():
        for operation_id in manifest.resources:
            operation = operations.get(operation_id)
            assert operation is not None, f'{manifest.id}: no operation {operation_id}'
            assert operation.annotations.get('readOnlyHint'), f'{manifest.id}: {operation_id} is not read-only'
        for operation_id in manifest.actions:
            operation = operations.get(operation_id)
            assert operation is not None, f'{manifest.id}: no operation {operation_id}'
            assert not operation.annotations.get('readOnlyHint'), f'{manifest.id}: {operation_id} is read-only'


def test_a_panel_declares_exactly_the_permissions_its_operations_need():
    for manifest in panel.manifests():
        wanted = set()
        for operation_id in (*manifest.resources, *manifest.actions):
            operation = operations.get(operation_id)
            assert operation is not None, f'{manifest.id}: no operation {operation_id}'
            wanted |= set(operation.permissions)
        assert set(manifest.permissions) == wanted, (
            f'{manifest.id}: declares {manifest.permissions}, needs {sorted(wanted)}'
        )


def test_every_contributed_name_exists_and_is_owned_once():
    from ai import skills
    from ai.previews import registered_kinds
    from ai.tools import TOOLS

    owners: dict[tuple[str, str], str] = {}
    for manifest in panel.manifests():
        for kind, names in (
            ('tool', manifest.tools),
            ('skill', manifest.skills),
            ('preview', manifest.previews),
            ('tool_ui', manifest.tool_uis),
            ('command', manifest.commands),
        ):
            for name in names:
                key = (kind, name)
                assert key not in owners, f'{name} is declared by {owners.get(key)} and {manifest.id}'
                owners[key] = manifest.id
        for name in manifest.tools:
            assert name in TOOLS, f'{manifest.id}: no tool {name}'
        for name in manifest.skills:
            assert name in skills.BUILTIN, f'{manifest.id}: no skill {name}'
        for name in manifest.previews:
            assert name in registered_kinds(), f'{manifest.id}: no previewer {name}'


def test_the_todo_panel_owns_the_todo_capability():
    manifest = panel.get('todos')
    assert manifest is not None
    assert 'todo.list' in manifest.resources
    assert {'todo.add', 'todo.update', 'todo.complete', 'todo.delete'} <= set(manifest.actions)
    # Deletion is destructive: its operation must ask for approval.
    assert operations.get('todo.delete').approval is True
