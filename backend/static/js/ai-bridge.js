/* The page's door to the AI island.
 *
 * The island is an ES module, so it cannot see this page's classic-script `const`s (`workflow`,
 * `canvas`, `LayoutStrategy` are global LEXICAL bindings, not window properties). This file is the
 * one place that lends them out, plus the top menu's toggle. Getters, because every binding here is
 * declared by a script that may evaluate after this one; `typeof` keeps a page that lost one honest.
 */
window.__cixiHost = {
    get workflow() {
        return typeof workflow === 'undefined' ? null : workflow;
    },
    get canvas() {
        return typeof canvas === 'undefined' ? null : canvas;
    },
    get LayoutStrategy() {
        return typeof LayoutStrategy === 'undefined' ? null : LayoutStrategy;
    },
    get showDialog() {
        return typeof showDialog === 'function' ? showDialog : null;
    },
    get renderChartPreview() {
        return typeof renderChartPreview === 'function' ? renderChartPreview : null;
    },
};

/* The top menu's AI entry. The island owns the panel and its dock chrome. */
function openAiWorkspace() {
    if (window.CixiAiPanel) window.CixiAiPanel.toggle();
}

/* The module graph is loaded after the page's buttons exist. Until `installAiPanel` replaces this
   stub, an entry point is a UI intent, not a function to lose: keep the calls and replay them once
   the island has painted. `main.tsx` owns the replay (the dock is not mounted yet here). */
(function () {
    if (window.CixiAiPanel) return;
    var pending = window.__cixiAiPending = [];
    function later(name) {
        return function () {
            pending.push({ name: name, args: Array.prototype.slice.call(arguments) });
        };
    }
    window.CixiAiPanel = {
        command: later('command'),
        askAbout: later('askAbout'),
        openPanel: later('openPanel'),
        mountArtifactGroup: later('mountArtifactGroup'),
        setProvider: later('setProvider'),
        setModel: later('setModel'),
        setSkills: later('setSkills'),
        setWidth: later('setWidth'),
        open: later('open'),
        close: later('close'),
        toggle: later('toggle'),
        isBusy: function () { return false; },
    };
})();
