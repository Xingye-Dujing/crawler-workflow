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

/* The top menu's AI entry. The island owns the panel and its dock chrome, so the page only asks it
   to toggle; before the module has evaluated there is nothing to toggle. */
function openAiWorkspace() {
    if (window.CixiAiPanel) window.CixiAiPanel.toggle();
}
