/* Drives the real node-analysis.js + split-live.js: live downstream count and shard assignment.
 * Usage: node harness_split_live.mjs <jsDir>
 */
import fs from 'node:fs';
import vm from 'node:vm';

import { baseSandbox, fixWindow } from './harness_dom.mjs';
import { loadPageScripts } from './page_scripts.mjs';

const jsDir = process.argv[2];
const sandbox = baseSandbox();
vm.createContext(sandbox);
fixWindow(vm, sandbox);
sandbox.I18n = { lang: 'en', t: (key) => ({ 'settings.splitLive': 'Connected output files' })[key] || key };
sandbox.escapeHtml = (value) => String(value);
sandbox.registerSettingsRenderer = () => {};

const calls = [];
const nodes = {
    split1: { id: 'split1', type: 'analysis', params: { operation: 'split_table', shard_column: '自定义分片' } },
    out1: { id: 'out1', type: 'output', params: {} },
    out2: { id: 'out2', type: 'output', params: {} },
    viz1: { id: 'viz1', type: 'visualize', params: {} },
};
const connections = [{ from: 'split1', to: 'out1' }];
sandbox.canvas = {
    nodes: nodes,
    connections: connections,
    connectNodes(from, to) {
        calls.push(['connect', from, to]);
        connections.push({ from, to });
        return 'connected';
    },
};

loadPageScripts(sandbox, { jsDir, only: ['panels/node-analysis.js', 'panels/split-live.js'] });
sandbox.initSplitLive();

const document = sandbox.document;
const panel = document.createElement('div');
document.body.appendChild(panel);
panel.innerHTML = sandbox.renderOperatorPanel('split1', {}, {
    panel: [{ key: '_live', labelKey: 'settings.splitLive', control: 'live' }],
});
sandbox.refreshSplitLive();

const out = {};
const label = panel.querySelector('[data-split-count]');
out.initial = label ? label.textContent : 'missing';
out.forwarded = sandbox.canvas.connectNodes('split1', 'out2');
out.arguments = calls[0];
out.afterConnect = label ? label.textContent : 'missing';
out.shardIndexes = [nodes.out1.params.shard_index, nodes.out2.params.shard_index];
out.shardColumns = [nodes.out1.params.shard_column, nodes.out2.params.shard_column];
out.vizUntouched = Object.keys(nodes.viz1.params).length === 0;
out.directCount = sandbox.splitLiveCount('split1');

/* A deleted wire must release its shard filter, and the column name must be the panel's own
   `split_shard_column`, not a second hard-coded '分片'. */
connections.splice(1, 1);
sandbox.splitLiveAssignShards();
out.afterDisconnect = {
    liveCount: sandbox.splitLiveCount('split1'),
    keptIndex: nodes.out1.params.shard_index,
    staleIndex: nodes.out2.params.shard_index === undefined,
    staleColumn: nodes.out2.params.shard_column === undefined,
    keptColumn: nodes.out1.params.shard_column,
};
nodes.out1.params.enabled = false;
out.disabledOutputCount = sandbox.splitLiveCount('split1');

fs.writeFileSync(1, JSON.stringify(out));
