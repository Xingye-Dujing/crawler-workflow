/* Drives every bottom-docked panel in the REAL workflow.js + app.js + schedules.js.
 *
 * Console, 运行记录, 导出产物 and the rest share one screen slot, and each writes an
 * inline height when its resize handle is dragged. An inline height beats the CSS
 * `height: 0` that hides a panel, so a panel that is closed by dropping `.open`
 * alone stays visually expanded — which is how two of them ended up stacked on
 * top of each other. This loads all three scripts in one sandbox (workflow.js needs
 * what app.js defines and vice versa; the schedule panel's toggle lives in
 * schedules.js, so that file is loaded for the same reason), and checks:
 *   · opening any one of them closes the others AND clears their inline
 *     height;
 *   · each dock's resize handle really exists;
 *   · the cookie dialog's resize bounds follow the viewport instead of a fixed
 *     500px ceiling.
 *
 * The list below is no longer a second source of truth: it is `PanelHost.rendererIds()` from the
 * real `js/panel-host.js`, and the Python driver compares that table with the classic manifests.
 * `test_frontend_schedules.py` fails a panel that is docked but missing from the matrix.
 *
 * Usage: node harness_panels.mjs <module.js> …   (workflow.js, app.js's catalogue, app.js, schedules.js)
 */
import vm from 'node:vm';

import { baseSandbox, fixWindow } from './harness_dom.mjs';
import { sourcesWithCompanions } from './companions.mjs';

/* Every module the driver named, in the order it named them, each followed by the files split out
   of it (see companions.mjs) — the cookie panel now lives in its own file, and this harness drives
   its dock. One dock rule is read out of app.js's OWN text, so its source is found by name — and by
   the names of everything that was later cut out of it, or the rule would read a moved file as an
   absent one. */
const paths = process.argv.slice(2);
const sources = sourcesWithCompanions(paths);
const appSrc = sourcesWithCompanions(paths.filter((p) => /(^|[\\/])app\.js$/.test(p))).join('\n;\n');

const sandbox = {
    ...baseSandbox(),
    console: { log() {}, warn() {}, error() {} },
    localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
};
vm.createContext(sandbox);
fixWindow(vm, sandbox);
for (const code of sources) vm.runInContext(code, sandbox);

/* Every dock id comes from the host's renderer table, which is checked against the classic
   manifests by the Python driver. The harness keeps no second list. */
const panels = sandbox.PanelHost.panels();
const ids = panels.map((row) => row.dom);
const idForDom = Object.fromEntries(panels.map((row) => [row.dom, row.id]));

function state() {
    const out = {};
    for (const id of ids) {
        const el = sandbox.__byId(id);
        out[id] = { open: el.classList.contains('open'), height: el.style.height || '' };
    }
    return out;
}

const out = {};
/* The REAL panels/settings-panel.js is loaded by the Python driver (see the file list):
   its open() calls PanelHost.closeDock and clears height, which is the dock rule this
   matrix measures. Only refresh() is neutralised, so no schema request is booted. */
vm.runInContext('if (typeof SettingsPanel !== "undefined") SettingsPanel.refresh = async function () {};', sandbox);
/* Each opening must leave exactly one panel open, with no stale inline height. The target is
   cleared first so the host's open() sees a closed panel and asks the page's own toggle. */
for (const target of ids) {
    for (const id of ids) {
        const el = sandbox.__byId(id);
        el.classList.add('open');
        el.style.height = '300px';
    }
    sandbox.__byId(target).classList.remove('open');
    try {
        sandbox.PanelHost.open(idForDom[target]);
    } catch (e) {
        out[target] = 'THREW ' + String(e).slice(0, 120);
        continue;
    }
    const after = state();
    out[target] = {
        opened: ids.filter((id) => after[id].open),
        staleHeights: ids.filter((id) => after[id].height && !after[id].open),
    };
}

out.renderers = sandbox.PanelHost.rendererIds();
out.domIds = sandbox.PanelHost.domIds();
out.dockIds = sandbox.PanelHost.dockIds();
out.exportHandle = !!sandbox.__byId('exports-resize-handle');
out.datasetHandle = !!sandbox.__byId('dataset-resize-handle');
out.workflowsHandle = !!sandbox.__byId('workflows-resize-handle');
out.lexiconHandle = !!sandbox.__byId('lexicon-resize-handle');
out.dockedList = typeof sandbox.PanelHost.closeDock === 'function' ? 'helper present' : 'MISSING helper';

/* The lexicon search box is rebuilt by render() on every keystroke. Focus has to return to the
   NEW element, or the first character lands and the rest goes to <body> (canvas shortcuts). */
sandbox.lexiconManager._kind = 'stopword';
sandbox.lexiconManager._counts = { stopword: 0 };
sandbox.lexiconManager._last = [{ term: 'apple' }, { term: 'banana' }];
sandbox.lexiconManager._filter = '';
sandbox.lexiconManager.render();
sandbox.lexiconManager.setFilter('a');
const lexiconBox = sandbox.__byId('lexicon-filter');
out.lexiconFilter = {
    focused: !!(lexiconBox && lexiconBox.__focused),
    value: lexiconBox ? lexiconBox.value : null,
};
/* The cookie dialog's ceiling has to be viewport-derived, not 500px. */
out.cookieBounds = /maxW:\s*Math\.min\(760,\s*window\.innerWidth\s*-\s*40\)[\s\S]{0,80}maxH:\s*window\.innerHeight\s*-\s*40/.test(
    appSrc,
)
    ? 'viewport bounds' : 'still a fixed ceiling';
process.stdout.write(JSON.stringify(out));
