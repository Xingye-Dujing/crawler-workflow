/* Live downstream count for the table-split operator.
 *
 * The count is read from canvas.connections on every graph change; assigning each connected
 * output node its shard index is the only write, and it happens on a wire change (not on a
 * panel open). A wrapper must forward every argument or the connection it is observing is lost.
 */

function splitLiveAssignShards() {
    if (typeof canvas === 'undefined' || !canvas.connections || !canvas.nodes) return;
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
        if (String(source.params.operation || '') !== 'split_table' || target.type !== 'output') return;
        const outputs = canvas.connections.filter(function (candidate) {
            return candidate.from === wire.from && canvas.nodes[candidate.to] && canvas.nodes[candidate.to].type === 'output';
        });
        const index = outputs.findIndex(function (candidate) { return candidate.to === wire.to; }) + 1;
        if (!index) return;
        // The panel writes the canonical key the operator reads. A second spelling here would
        // send every output node looking for a column the operator never wrote.
        const column = String(source.params.shard_column || '').trim() || '分片';
        target.params.shard_column = column;
        target.params.shard_index = index;
    });
}

function initSplitLive() {
    if (typeof canvas === 'undefined' || !canvas.connectNodes) return;
    if (!canvas.connectNodes.__splitLiveWrapped) {
        const original = canvas.connectNodes;
        canvas.connectNodes = function () {
            const result = original.apply(this, arguments);
            splitLiveAssignShards();
            if (typeof refreshSplitLive === 'function') refreshSplitLive();
            return result;
        };
        canvas.connectNodes.__splitLiveWrapped = true;
    }
    /* Deleting a wire goes through the canvas's own key/context-menu paths; a short
       delegated repaint keeps the readout honest without editing the frozen canvas module. */
    document.addEventListener('click', function () {
        setTimeout(function () {
            splitLiveAssignShards();
            if (typeof refreshSplitLive === 'function') refreshSplitLive();
        }, 0);
    });
    splitLiveAssignShards();
    if (typeof refreshSplitLive === 'function') refreshSplitLive();
}

document.addEventListener('DOMContentLoaded', function () { initSplitLive(); });
