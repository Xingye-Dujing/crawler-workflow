"""One run = one export folder: the tree, the entry shape and the resolver."""

from __future__ import annotations

import os

import pytest

from services.exports.groups import (
    LEGACY_GROUP,
    MANUAL_GROUP,
    build_tree,
    group_name,
    list_group,
    resolve_listed_member,
)

pytestmark = pytest.mark.unit


@pytest.fixture()
def root(tmp_path):
    export = tmp_path / 'exports'
    export.mkdir()
    group = export / 'wf_2026-01-01_10-00-00'
    group.mkdir()
    (group / 'a.csv').write_text('a\n', encoding='utf-8')
    (group / 'report-x.html').write_text('<html></html>', encoding='utf-8')
    manual = export / MANUAL_GROUP
    manual.mkdir()
    (manual / 'chart.png').write_bytes(b'x')
    (export / 'legacy.csv').write_text('l\n', encoding='utf-8')
    (export / 'migration_manifest.json').write_text('{}', encoding='utf-8')
    unrelated = export / 'sub'
    unrelated.mkdir()
    (unrelated / 'deep.csv').write_text('d\n', encoding='utf-8')
    return export


def test_the_tree_lists_a_run_the_manual_shelf_and_the_legacy_root(root):
    ledger = [
        {'run_id': 'r1', 'workflow_name': 'wf', 'started_at': '2026-01-01', 'export_group': 'wf_2026-01-01_10-00-00'}
    ]
    groups = {row['id']: row for row in build_tree(str(root), ledger)}
    assert set(groups) == {'wf_2026-01-01_10-00-00', MANUAL_GROUP, LEGACY_GROUP}
    assert sorted(row['name'] for row in groups['wf_2026-01-01_10-00-00']['files']) == ['a.csv', 'report-x.html']
    assert [row['name'] for row in groups[MANUAL_GROUP]['files']] == ['chart.png']
    # Only a real flat file belongs to the legacy bucket; bookkeeping does not.
    assert [row['name'] for row in groups[LEGACY_GROUP]['files']] == ['legacy.csv']
    assert 'sub' not in groups, 'an arbitrary folder under exports is not a run group'


def test_a_listed_entry_carries_its_kind_and_download_rule(root):
    files = {row['name']: row for row in list_group(str(root), 'wf_2026-01-01_10-00-00')}
    assert files['a.csv']['kind'] == 'csv' and files['a.csv']['downloadable'] is True
    assert files['report-x.html']['kind'] == 'report' and files['report-x.html']['downloadable'] is False


def test_a_named_group_is_never_widened_but_a_name_without_one_may_find_the_manual_shelf(root):
    path, group = resolve_listed_member(str(root), 'wf_2026-01-01_10-00-00', 'a.csv')
    assert path and group == 'wf_2026-01-01_10-00-00'
    # The file exists at the legacy root, but the request named this group: it must not find it.
    missing, named = resolve_listed_member(str(root), 'wf_2026-01-01_10-00-00', 'legacy.csv')
    assert missing == '' and named == 'wf_2026-01-01_10-00-00'
    manual, group2 = resolve_listed_member(str(root), '', 'chart.png')
    assert manual and group2 == MANUAL_GROUP
    legacy, group3 = resolve_listed_member(str(root), '', 'legacy.csv')
    assert legacy and group3 == LEGACY_GROUP
    # The legacy id is one browse key: it resolves the flat root and the migration folder.
    legacy2, group4 = resolve_listed_member(str(root), LEGACY_GROUP, 'legacy.csv')
    assert legacy2 and group4 == LEGACY_GROUP


def test_a_long_chinese_workflow_name_stays_inside_the_byte_budget(tmp_path):
    name = group_name('长' * 80, '2026-01-01T10:00:00', str(tmp_path))
    segment = os.path.basename(name)
    assert len(segment.encode('utf-8')) <= 255
    assert segment.endswith('_2026-01-01_10-00-00')
