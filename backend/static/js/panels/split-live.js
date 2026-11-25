/* Live downstream count for the table-split operator.
 *
 * The count and the shard assignment are read from canvas.connections on every graph change;
 * assigning each connected output node its shard index is the only write, and it happens on a
 * wire change (not on a panel open). A wrapper must forward every argument or the connection it
 * is observing is lost.
 *
 * "Connected output files" means the outputs a RUN will actually execute: a disabled node/type
 * is dropped by the engine's effective graph, so counting it here made the panel promise a shard
 * the analysis node would never produce.
 */

function splitLiveEnabled(node) {
    if (!node) return false;
    if (typeof canvas === 'undefined') return false;
    if ((canvas.disabledTypes || []).indexOf(node.type) >= 0) return false;
    const params = node.params || {};
    /* ``enabled`` is read the way the server reads it (blank = on). The two JSON spellings of
       false are the ones the canvas can actually store. */
    return !(params.enabled === false || params.enabled === 'false');
}

function splitLiveCount(nodeId) {
    if (typeof canvas === 'undefined' || !canvas.connections) return 0;
    if (!splitLiveEnabled(canvas.nodes[nodeId])) return 0;
    return canvas.connections.filter(function (wire) {
        const target = canvas.nodes[wire.to];
        return wire.from === nodeId && target && target.type === 'output' && splitLiveEnabled(target);
    }).length;
}

function splitLiveAssignShards(persist) {
    if (typeof canvas === 'undefined' || !canvas.connections || !canvas.nodes) return;
    const before = JSON.stringify(
        Object.keys(canvas.nodes).sort().map(function (id) {
            const params = (canvas.nodes[id] && canvas.nodes[id].params) || {};
            return [id, params.shard_column, params.shard_index];
        })
    );
    // Clear before assigning. A deleted wire would otherwise leave its output node filtering by
    // the old shard index forever — the live count would say 1 while the node still writes 2/3.
    // These two fields belong to this assignment; no settings panel writes them by hand.
    Object.keys(canvas.nodes).forEach(function (id) {
        const node = canvas.nodes[id];
        if (!node || node.type !== 'output' || !node.params) return;
        delete node.params.shard_column;
        delete node.params.shard_index;
    });
    canvas.connections.forEach(function (wire) {
        const source = canvas.nodes[wire.from];
        const target = canvas.nodes[wire.to];
        if (!source || !target || !source.params || !target.params) return;
        if (String(source.params.operation || '') !== 'split_table') return;
        if (target.type !== 'output' || !splitLiveEnabled(source) || !splitLiveEnabled(target)) return;
        const outputs = canvas.connections.filter(function (candidate) {
            const node = canvas.nodes[candidate.to];
            return candidate.from === wire.from && node && node.type === 'output' && splitLiveEnabled(node);
        });
        const index = outputs.findIndex(function (candidate) { return candidate.to === wire.to; }) + 1;
        // The panel writes the canonical key the operator reads. A second spelling here would
        // send every output node looking for a column the operator never wrote.
        const column = String(source.params.shard_column || '').trim() || '分片';
        target.params.shard_column = column;
        target.params.shard_index = index;
    });
    const after = JSON.stringify(
        Object.keys(canvas.nodes).sort().map(function (id) {
            const params = (canvas.nodes[id] && canvas.nodes[id].params) || {};
            return [id, params.shard_column, params.shard_index];
        })
    );
    /* The assignment is a real canvas edit when it changes something, so an undo snapshot taken
       after it describes the same graph. A page load/panel rebuild passes ``false``: deriving the
       fields there must not add an undo step nobody performed. */
    if (persist && before !== after && typeof canvas.saveState === 'function') canvas.saveState();
}

function initSplitLive() {
    if (typeof canvas === 'undefined' || !canvas.connectNodes) return;
    if (!canvas.connectNodes.__splitLiveWrapped) {
        const original = canvas.connectNodes;
        canvas.connectNodes = function () {
            const result = original.apply(this, arguments);
            splitLiveAssignShards(true);
            if (typeof refreshSplitLive === 'function') refreshSplitLive();
            return result;
        };
        canvas.connectNodes.__splitLiveWrapped = true;
    }
    /* Deleting a wire goes through the canvas's own key/context-menu paths; a short delegated
       repaint keeps the readout honest without editing the frozen canvas module. */
    document.addEventListener('click', function () {
        setTimeout(function () {
            splitLiveAssignShards(true);
            if (typeof refreshSplitLive === 'function') refreshSplitLive();
        }, 0);
    });
    splitLiveAssignShards(false);
    if (typeof refreshSplitLive === 'function') refreshSplitLive();
}

document.addEventListener('DOMContentLoaded', function () { initSplitLive(); });
