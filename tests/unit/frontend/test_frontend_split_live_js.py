"""The real split-panel JS: a live downstream count and per-output shard indexes."""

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
HARNESS = ROOT / 'tests' / 'frontend' / 'harness_split_live.mjs'


def _run():
    proc = run_node(str(HARNESS), str(JS_DIR))
    assert proc.returncode == 0, proc.stderr[-2000:]
    return json.loads(proc.stdout)


class TestSplitLivePanel:
    def test_the_live_row_counts_only_output_nodes(self):
        out = _run()
        assert out['initial'] == '1', out
        assert out['afterConnect'] == '2', out
        assert out['directCount'] == 2

    def test_the_connection_wrapper_forwards_its_arguments(self):
        out = _run()
        assert out['forwarded'] == 'connected'
        assert out['arguments'] == ['connect', 'split1', 'out2']

    def test_each_connected_output_gets_its_own_shard_index_and_the_panels_column(self):
        out = _run()
        assert out['shardIndexes'] == [1, 2], out
        # The panel writes the canonical `shard_column`; a hard-coded '分片' here would send
        # every output node looking for a column the operator never wrote.
        assert out['shardColumns'] == ['自定义分片', '自定义分片'], out
        assert out['vizUntouched'] is True

    def test_a_deleted_wire_releases_its_stale_shard_filter(self):
        out = _run()
        state = out['afterDisconnect']
        assert state['liveCount'] == 1, out
        assert state['keptIndex'] == 1, out
        assert state['staleIndex'] is True, 'the disconnected node still filters by its old shard index'
        assert state['staleColumn'] is True, 'the disconnected node still carries the old shard column'
        assert state['keptColumn'] == '自定义分片', out

    def test_a_disabled_output_is_not_counted(self):
        out = _run()
        assert out['disabledOutputCount'] == 0, 'a disabled output does not run, so it is not a shard'

    def test_loading_or_applying_a_canvas_derives_the_shard_indices(self):
        """AI-applied/imported/open workflows bypass connectNodes, so the load path must derive."""
        source = (JS_DIR / 'workflow.js').read_text(encoding='utf-8')
        assert 'splitLiveAssignShards(false)' in source
