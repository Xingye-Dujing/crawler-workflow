"""The real panels/batch.js: selection, folder select and batch calls (node harness)."""

import json
import shutil
from pathlib import Path

import pytest
from node_runner import run_node

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(shutil.which('node') is None, reason='node not installed'),
]

ROOT = Path(__file__).resolve().parents[3]
JS_DIR = ROOT / 'backend' / 'static' / 'js'
HARNESS = ROOT / 'tests' / 'frontend' / 'harness_batch.mjs'


def _run():
    proc = run_node(str(HARNESS), str(JS_DIR))
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads(proc.stdout)


class TestBatchPanels:
    def test_every_managed_panel_gets_a_toolbar_and_checkboxes(self):
        out = _run()
        assert out['toolbars'] == [True, True], out['toolbars']
        assert out['checkboxes'] == 3, out['checkboxes']
        # The strip is the left part of the existing action row, not a second header item.
        assert out['toolbarFirst'] is True, out
        assert out['i18nAttrs'] == ['batch.selected', 'batch.download', 'batch.remove', 'batch.clear'], out

    def test_a_single_pick_and_a_folder_pick_share_one_selection(self):
        out = _run()
        assert out['afterOne'] == 1
        assert out['afterFolder'] == [
            '["a.csv","run-1"]',
            '["b.csv","run-1"]',
            '__folder__:run-1',
        ], out['afterFolder']
        assert out['folderSkipsUndownloadable'] is True
        # The folder marker is a shortcut, not an item: two files selected, not three.
        assert out['countLabel'].endswith('2'), out['countLabel']
        assert out['itemCount'] == 2, out

    def test_download_posts_the_selection_to_the_zip_endpoint(self):
        out = _run()
        assert out['download']['url'] == '/api/exports/download-batch'
        assert out['download']['method'] == 'POST'
        assert out['download']['names'] == ['a.csv', 'b.csv']
        assert '2' in out['download']['toast']

    def test_delete_asks_once_and_uses_the_existing_single_file_route(self):
        out = _run()
        assert out['remove']['dialogs'] == 1, 'batch delete opened more than one dialog'
        assert out['remove']['url'] == '/api/data/datasets/d1'
        assert out['remove']['method'] == 'DELETE'
        assert out['remove']['cleared'] == 0
