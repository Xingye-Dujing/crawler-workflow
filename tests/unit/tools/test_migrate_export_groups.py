"""The one-time flat-export migration keeps the ledger and the disk in agreement.

These cases use a fake run store and a real temp folder: the tool runs against the runtime's
``paths``/``stores`` modules, so the test patches exactly those two seams.
"""

from __future__ import annotations

import importlib.util
import json
import types
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[3]
_SPEC = importlib.util.spec_from_file_location(
    'migrate_export_groups_tool', REPO / 'tools' / 'migrate_export_groups.py'
)
migrate = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(migrate)


class FakeStore:
    def __init__(self, rows):
        self.rows = rows
        self.groups = {}
        self.files = []
        self.forgotten = []

    def find_file(self, name):
        return self.rows.get(name)

    def get_run(self, run_id):
        return {'run_id': run_id, 'export_group': self.rows.get('_run:' + run_id, '')}

    def set_export_group(self, run_id, group):
        self.groups[run_id] = group

    def set_file_group(self, run_id, name, group):
        self.files.append((run_id, name, group))

    def record_file(self, run_id, node_id, name, kind, group=''):
        self.files.append((run_id, name, group, 'record'))
        self.rows[name] = {'run_id': run_id, 'group': group, 'node_id': node_id, 'kind': kind}

    def forget_file(self, name, *, group=None, run_id=None):
        self.forgotten.append((name, group))
        return 1


@pytest.fixture()
def export_root(tmp_path, monkeypatch):
    root = tmp_path / 'exports'
    root.mkdir()
    active = types.SimpleNamespace(export_dir=str(root))

    import runtime.paths
    import runtime.stores

    monkeypatch.setattr(runtime.paths, 'active', lambda: active)
    store = FakeStore(
        {
            'run-a.csv': {'run_id': 'r1', 'group': 'wf_2026-01-01_00-00-00', 'node_id': 'n1', 'kind': 'export'},
        }
    )
    monkeypatch.setattr(runtime.stores, 'get_run_store', lambda: store)
    return root, store


def test_a_run_file_moves_into_its_group_and_a_stranger_into_the_history_bucket(export_root):
    root, store = export_root
    (root / 'run-a.csv').write_text('a', encoding='utf-8')
    (root / 'orphan.csv').write_text('o', encoding='utf-8')

    result = migrate.migrate()

    assert result['moved'] == 2
    assert (root / 'wf_2026-01-01_00-00-00' / 'run-a.csv').is_file()
    assert (root / '_历史产物' / 'orphan.csv').is_file()
    assert store.groups == {'r1': 'wf_2026-01-01_00-00-00'}
    assert store.files == [('r1', 'run-a.csv', 'wf_2026-01-01_00-00-00')]
    manifest = json.loads((root / 'migration_manifest.json').read_text(encoding='utf-8'))
    assert {row['old'] for row in manifest['files']} == {'run-a.csv', 'orphan.csv'}


def test_a_collision_renames_the_file_and_the_ledger_row_together(export_root):
    root, store = export_root
    (root / 'wf_2026-01-01_00-00-00').mkdir()
    (root / 'wf_2026-01-01_00-00-00' / 'run-a.csv').write_text('already there', encoding='utf-8')
    (root / 'run-a.csv').write_text('newer', encoding='utf-8')

    migrate.migrate()

    assert (root / 'wf_2026-01-01_00-00-00' / 'run-a-1.csv').is_file()
    assert ('r1', 'run-a-1.csv', 'wf_2026-01-01_00-00-00', 'record') in store.files
    assert ('run-a.csv', '') in store.forgotten


def test_dry_run_moves_nothing_and_reverse_puts_the_files_back(export_root):
    root, _store = export_root
    (root / 'run-a.csv').write_text('a', encoding='utf-8')
    preview = migrate.migrate(dry_run=True)
    assert preview['moved'] == 1 and (root / 'run-a.csv').is_file()

    migrate.migrate()
    assert not (root / 'run-a.csv').exists()
    assert migrate.reverse()['restored'] == 1
    assert (root / 'run-a.csv').is_file()
