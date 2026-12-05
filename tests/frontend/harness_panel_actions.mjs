/* Runs the REAL panel actions of workflow.js under node.
 *
 * The panels themselves are rendered and asserted elsewhere; what had never been
 * executed is the click behind the row — 继续 / 重新开始 / 删除 / 详情 on a stored
 * run, download / view / delete on an export file, rename / delete on a dataset,
 * Kill on a process row, and the three top-bar controls that write settings
 * (pin, background, language). Each of those is a request body, a confirmation, or
 * a "which endpoint" decision, so a mistake is silent data loss or a paid re-crawl.
 *
 * The decisions worth pinning:
 *   · discarding a run also drops its "already crawled" claims, so a restart
 *     re-crawls instead of returning fewer rows;
 *   · deleting a FINISHED run keeps them (it must not resurrect items as unseen),
 *     so the two paths hit different endpoints;
 *   · every destructive action asks first, and an answer of "no" sends nothing;
 *   · while a run is going, continue/restart refuse instead of queueing a
 *     second attempt at the same data;
 *   · a dataset a saved workflow still points at is refused client-side too;
 *   · the language switch re-renders every JS-built surface, not just the
 *     attribute-stamped ones.
 *
 * Usage: node harness_panel_actions.mjs <module.js> …  (canvas, workflow, stats, app.js's catalogue, app, menu)
 * Prints one JSON object to stdout.
 */
import fs from 'node:fs';
import vm from 'node:vm';

import { baseSandbox, fixWindow, resetWorld } from './harness_dom.mjs';
import { sourceOf } from './companions.mjs';

const paths = process.argv.slice(2);
const src = sourceOf(...paths);

const answers = { confirm: true, dialog: null };
/* Every dialog spec the modules under test asked for, in order. A dialog WITH an
   input is answered by the real showDialog with `b.value !== undefined ? b.value :
   inputEl.value`, so a confirm button carrying its own value token silently
   replaces whatever the user typed — the shape of the spec is therefore part of
   what a scenario asserts, not an implementation detail. */
const dialogSpecs = [];
const requests = [];
const toasts = [];
const opened = [];
const sandbox = {
    ...baseSandbox(),
    confirm: () => answers.confirm,
    alert: () => {},
    open: (url) => opened.push(String(url)),
};
vm.createContext(sandbox);
fixWindow(vm, sandbox);
vm.runInContext(
    `${src}
     ;globalThis.__pa = { resumeBar, runsManager, exportsManager, datasetManager, dataNodes,
                          workflow, canvas, historyPanel, processesPoll, killProcess,
                          togglePin, setBg, setLang, closeDockedPanels, RunState, wfFiles,
                          Diagnostics, estimateCost, renderCostSummary, lexiconManager };`,
    sandbox,
);

/* Installed after the load so the real function bodies see them. */
sandbox.showToast = (m) => toasts.push(String(m));
sandbox.showDialog = async (spec) => {
    answers.spec = spec;
    dialogSpecs.push({
        hasInput: !!(spec && spec.input),
        buttons: (spec && spec.buttons || []).map((b) => ({
            label: b.label,
            primary: !!b.primary,
            /* '<absent>' and 'null' mean different things to the real resolver:
               the first falls back to the input, the second answers null (cancel). */
            value: 'value' in b ? String(b.value) : '<absent>',
        })),
    });
    if (typeof answers.dialog === 'function') return answers.dialog(spec);
    if (answers.dialog !== null && answers.dialog !== undefined) return answers.dialog;
    /* A plain confirmation now comes from the app's own dialog rather than from
       `window.confirm`, which this harness has always let a scenario flip with
       `answers.confirm`. Read the same switch here, so "declined" still means one
       thing across the whole file — and so a migrated call site cannot quietly
       become untestable. */
    const buttons = (spec && spec.buttons) || [];
    const go = buttons.find((b) => b.value !== undefined && b.value !== null);
    /* Only a PLAIN confirmation inherits the switch: a dialog with an input is answered
       by what the user typed, and `answers.confirm` has no text to give it. */
    return answers.confirm && go && !(spec && spec.input) ? go.value : null;
};

/* One answer for every URL would be a lie: `execute()` starts by probing the
 * cookie status, then the run-gate settings, then posts the run — a single shared
 * object would satisfy one of those three and silently abort the rest, and the
 * scenario would report "no request" for a click that works in the browser. So the
 * stub routes by URL, with defaults that let a run reach the POST. */
const defaultRoutes = () => ({
    '/api/cookies/status': { ok: true, cookies: { zhihu: true }, accounts: {}, rows: [] },
    // `setLang` repaints the Cookie guide and the account status line (both are JS-built from
    // catalogue keys), so these endpoints are now reached on a language switch — an answer with
    // no `flows`/`profiles` makes `renderCookieGuide` throw and take the whole module fixture down.
    '/api/cookies/flow': { ok: true, flows: [] },
    '/api/browser/profiles': { ok: true, profiles: [] },
    '/api/settings': { ok: true, settings: { cookie_preflight_before_run: false } },
    '/api/workflow/execute': { ok: true, run_id: 'newrun1' },
    '/api/runs/discard': { ok: true },
    '/api/runs/delete': { ok: true },
    '/api/runs/clear': { ok: true, removed: { runs: 3 } },
    '/api/exports/clear': { ok: true, removed: 2, left: 0 },
    '/api/data/clear': { ok: true, removed: 4 },
    '/api/exports/delete': { ok: true },
    '/api/workflow/processes/kill': { ok: true, message: 'killed' },
});
const routes = defaultRoutes();
let answer = { ok: true };
/** Override one route's answer for a refusal scenario. A single shared fallback
 *  object cannot express "the delete failed but the rest of the page still works". */
function route(path, value) {
    routes[path] = value;
}
sandbox.fetch = (url, opts) => {
    const path = String(url).split('?')[0];
    /* The canvas reporter (workflow-active.js) posts a background fact, not an action this harness
       measures: keeping it out of `requests` is what makes "the button sent nothing" mean that. */
    if (path !== '/api/ai/ws/active-workflow') {
        requests.push({ url: String(url), method: (opts && opts.method) || 'GET', body: opts && opts.body });
    }
    const answered = Object.prototype.hasOwnProperty.call(routes, path) ? routes[path] : answer;
    /* `fetchJSON` reads `.text()` and parses it, while the rest of the app calls
       `.json()`; a response stub with only one of the two makes every dataset
       action look like a crash for a reason that has nothing to do with the code. */
    const text = JSON.stringify(answered);
    return Promise.resolve({
        ok: true,
        json: () => Promise.resolve(answered),
        text: () => Promise.resolve(text),
    });
};
/* setInterval is used by the language switch to re-stamp the canvas; capture it so
   nothing fires after the scenario that scheduled it. */
sandbox.setInterval = () => 1;
sandbox.clearInterval = () => {};

const pa = sandbox.__pa;
const doc = sandbox.document;
const out = {};

function id(name) {
    return doc.getElementById(name);
}

function fresh() {
    resetWorld(sandbox);
    sandbox.localStorage.removeItem('crawler_settings');
    sandbox.localStorage.removeItem('crawler_canvas');
    requests.length = 0;
    toasts.length = 0;
    opened.length = 0;
    answers.confirm = true;
    answers.dialog = null;
    dialogSpecs.length = 0;
    answer = { ok: true };
    /* A scenario's `route()` override has to die with the scenario: merging the
       defaults over the top would leave it live for every later section, which is
       how a stubbed 409 once made three unrelated scenarios share one verdict. */
    Object.keys(routes).forEach((key) => delete routes[key]);
    Object.assign(routes, defaultRoutes());
    pa.resumeBar.hide();
    /* These scenarios exercise panel ACTIONS, not the 当前工作流 tab. The canvas is
       empty here, so the workflow tab (the real default) legitimately asks the server
       nothing; pin the all-records list so "reloads after a write" stays observable. */
    pa.runsManager._tab = 'all';
    pa.runsManager._shown = [];
    pa.exportsManager._groups = [];
    pa.datasetManager._last = [];
    pa.datasetManager._compare = [];
    pa.datasetManager._merge = [];
    pa.wfFiles._last = [];
    pa.workflow.currentFile = null;
    Object.keys(pa.canvas.nodes).forEach((key) => delete pa.canvas.nodes[key]);
    pa.canvas.connections = [];
    pa.canvas._settingsNodeId = null;
    /* Diagnostics auto-fires off saveState on a debounce; the sandbox runs timers
       immediately, so a background /api/workflow/diagnostics POST would land inside an
       unrelated scenario's exact-request assertion. Neutralise the schedule here; the
       diagnostics scenarios call refresh()/recompute() directly. */
    if (pa.Diagnostics) {
        if (pa.Diagnostics._timer) clearTimeout(pa.Diagnostics._timer);
        pa.Diagnostics._timer = null;
        pa.Diagnostics.schedule = function () {};
        pa.Diagnostics._columns = {};
        pa.Diagnostics._validation = { messages: [], perNode: {} };
        pa.Diagnostics._paramProblems = {};
        pa.Diagnostics._problems = {};
    }
    /* A scenario that pressed a run-starting button leaves the page "running",
       and every later continue/restart then refuses itself for the wrong reason. */
    pa.RunState.running = false;
    pa.canvas.init();
}

/** Let queued promises run: `execute()` is async and starts with a cookie probe,
 *  so a click that looked synchronous had in fact sent nothing yet. */
async function drain() {
    for (let i = 0; i < 8; i += 1) await new Promise((resolve) => setImmediate(resolve));
}

/** upload → output: the smallest canvas the shipped validator signs off on.
 *
 * `init()` is called once per scenario, never per node: it re-reads the stored
 * draft, and a draft written by the previous addNode would rebuild the canvas out
 * from under the params this helper is about to set. */
function addCanvasNode(type, params) {
    const nid = pa.canvas.addNode(type, 10, 10);
    if (params) {
        pa.canvas.nodes[nid].params = params;
        pa.canvas.updateNodeDisplay(nid);
    }
    return nid;
}

function addFlow() {
    const upload = addCanvasNode('upload', { dataset_id: 'ds1', dataset_name: 'a.csv', row_count: 3 });
    const save = addCanvasNode('output', { operation: 'save', format: 'csv', filename: 'a.csv' });
    pa.canvas.connections = [{ from: upload, to: save }];
    pa.canvas.scheduleRender();
    return [upload, save];
}

const RESUMABLE = {
    ok: true,
    runs: [{ run_id: 'abc123', started_at: '2026-01-02T03:04:05', node_done: 2, node_total: 5, rows_kept: 40 }],
};

/* ── the resume banner ─────────────────────────────────────────────── */
fresh();
out.banner_without_canvas_nodes = await (async () => {
    addCanvasNode('upload');
    Object.keys(pa.canvas.nodes).forEach((key) => delete pa.canvas.nodes[key]);
    return { candidate: await pa.resumeBar.refresh().then(() => pa.resumeBar.candidate), hidden: id('resume-banner').classList.contains('hidden') };
})();

fresh();
addFlow();
answer = RESUMABLE;
await pa.resumeBar.refresh();
out.banner_shown = {
    candidate: pa.resumeBar.candidate && pa.resumeBar.candidate.run_id,
    hidden: id('resume-banner').classList.contains('hidden'),
    text: id('resume-text').textContent,
    requested: requests.map((r) => ({ url: r.url, method: r.method })),
};
requests.length = 0;
pa.resumeBar.continueRun();
await drain();
out.banner_continue = {
    urls: requests.map((r) => r.url),
    toasts: toasts.slice(),
    resumedFrom: sentTo('/api/workflow/execute') && sentTo('/api/workflow/execute').resume_run_id,
};

fresh();
addFlow();
answer = RESUMABLE;
await pa.resumeBar.refresh();
requests.length = 0;
await pa.resumeBar.restart();
await drain();
out.banner_restart = {
    urls: requests.map((r) => r.url),
    discarded: sentTo('/api/runs/discard') ? [sentTo('/api/runs/discard')] : [],
    started: requests.some((r) => r.url.indexOf('/api/workflow/execute') === 0),
    toasts: toasts.slice(),
    hidden: id('resume-banner').classList.contains('hidden'),
};

fresh();
addFlow();
answer = { ok: false, error: 'server said no' };
await pa.resumeBar.refresh();
out.banner_failure = { candidate: pa.resumeBar.candidate, hidden: id('resume-banner').classList.contains('hidden') };

fresh();
addFlow();
answer = RESUMABLE;
await pa.resumeBar.refresh();
pa.resumeBar.dismiss();
out.banner_dismiss = { candidate: pa.resumeBar.candidate, hidden: id('resume-banner').classList.contains('hidden') };

/* ── the run-records panel ─────────────────────────────────────────── */
fresh();
pa.runsManager._shown = [{ run_id: 'r1', workflow_name: "It's 三亚" }];
requests.length = 0;
answer = { ok: true, name: 'report-x.html' };
answers.dialog = { value: 'go', input: '名字', toggles: {}, fields: {} };
await pa.exportsManager.report('r1', "It's 三亚");
out.report_dialog = { requested: requests.filter((r) => r.method === 'POST').length };

fresh();
answers.dialog = { value: 'ai', input: '名字', toggles: { 'rpt-sec-charts': false }, fields: { 'rpt-rows': '8' } };
answer = { ok: true, name: 'report-x.html' };
requests.length = 0;
await pa.exportsManager.report('r1', '名字');
// report() now reads the studio images first (a bodyless GET) before it asks, so
// the generate request is found by url rather than assumed to be the first call.
const generate = requests.find((r) => r.url.indexOf('/api/report/generate') === 0);
out.report_request = { url: generate && generate.url, body: generate && JSON.parse(generate.body) };

fresh();
answers.dialog = null;
requests.length = 0;
await pa.exportsManager.report('r1', '名字');
// A cancelled dialog makes no POST: the studio-images read it precedes the ask
// is a GET, and "sends nothing" has always meant "sends no write".
out.report_cancelled = { requested: requests.filter((r) => r.method === 'POST').length };

/* continue / restart refuse to start a second attempt while one is going */
fresh();
pa.RunState.running = true;
requests.length = 0;
pa.runsManager.continueRun('r9');
await drain();
out.busy_continue = { requested: requests.length, toasts: toasts.slice() };
requests.length = 0;
await pa.runsManager.restart('r9');
await drain();
out.busy_restart = { requested: requests.length };
pa.RunState.running = false;

/** The last recorded request to a path, parsed. `execute()` probes the cookie
 *  status and the run gate before it posts, so "requests[0]" is never the body a
 *  scenario is actually asserting on. */
function sentTo(path) {
    const found = requests.filter((r) => r.url.split('?')[0] === path).pop();
    return found && found.body ? JSON.parse(found.body) : null;
}

fresh();
requests.length = 0;
addFlow();
pa.runsManager.continueRun('r9');
await drain();
out.free_continue = {
    requested: requests.map((r) => r.url),
    /* The reason a click sent no run is always a toast: validation, the cookie
       probe, or the LLM pre-check. Printing it keeps a scaffolding mistake from
       reading like a product bug (and the reverse). */
    toasts: toasts.slice(),
    resume: sentTo('/api/workflow/execute') && sentTo('/api/workflow/execute').resume_run_id,
};

fresh();
addFlow();
answer = { ok: true };
requests.length = 0;
await pa.runsManager.restart('r9');
await drain();
out.free_restart = {
    urls: requests.map((r) => r.url),
    toasts: toasts.slice(),
    discarded: sentTo('/api/runs/discard') && sentTo('/api/runs/discard').run_id,
    startedWithoutResume: sentTo('/api/workflow/execute') && sentTo('/api/workflow/execute').resume_run_id,
};

/* A refused discard must not start the run: the old claims are still live, so the
   fresh attempt would quietly collect less and then claim the record was dropped. */
fresh();
addFlow();
route('/api/runs/discard', { ok: false, error: 'LOCK-REFUSED' });
requests.length = 0;
await pa.runsManager.restart('r9');
await drain();
out.restart_refused_by_server = {
    started: requests.some((r) => r.url.indexOf('/api/workflow/execute') === 0),
    toasts: toasts.slice(),
};

/* A declined confirmation sends nothing at all. */
fresh();
answers.confirm = false;
requests.length = 0;
await pa.runsManager.restart('r9');
out.restart_declined = { requested: requests.length };

fresh();
answers.confirm = false;
requests.length = 0;
await pa.runsManager.remove('r9', true);
out.remove_declined = { requested: requests.length };

/* An interrupted run is discarded (claims included); a finished one is deleted. */
fresh();
answers.confirm = true;
answer = { ok: true };
requests.length = 0;
await pa.runsManager.remove('r9', true);
out.remove_resumable = { url: requests[0].url, toast: toasts[0] };
fresh();
answers.confirm = true;
requests.length = 0;
await pa.runsManager.remove('r9', false);
out.remove_finished = { url: requests[0].url };
fresh();
route('/api/runs/delete', { ok: false, error: 'LOCK-REFUSED' });
route('/api/runs/discard', { ok: false, error: 'LOCK-REFUSED' });
requests.length = 0;
await pa.runsManager.remove('r9', false);
out.remove_refused_by_server = { toasts: toasts.slice() };

/* the per-node breakdown */
fresh();
/* The detail row toggles on "does my row already exist", and the stub's
   getElementById invents any id — so declare it absent first, exactly as a freshly
   rendered table has it. */
doc.absent.add('runs-mgr-detail-r1');
answer = {
    ok: true,
    run: {
        run_id: 'r1',
        nodes: [
            { node_id: 'node-1', node_type: 'source', status: 'done', row_count: 10 },
            { node_id: 'node-2', node_type: 'process', status: 'partial', row_count: 3 },
            { node_id: 'node-3', node_type: 'output', status: 'skipped', row_count: 0 },
            { node_id: 'node-4', node_type: 'misc', status: 'unknown-vocabulary', row_count: 0 },
        ],
    },
};
const row = doc.createElement('tr');
const button = doc.createElement('button');
button.closest = (sel) => (sel === 'tr' ? row : null);
row.appendChild(button);
await pa.runsManager.detail('r1', button);
const detail = doc.registry.get('runs-mgr-detail-r1');
out.detail_opened = {
    present: !!detail,
    cards: detail ? detail.children.length : 0,
    /* The node names come out of other people's pages, so the row has to be text. */
    escaped: detail ? detail.innerHTML.indexOf('<script') < 0 : false,
    kinds: detail ? Array.from(detail._classes).concat(detail.children.map((c) => c.className)) : [],
    requested: requests.map((r) => r.url),
};
doc.absent.delete('runs-mgr-detail-r1');
const fetchesBefore = requests.filter((r) => r.url.indexOf('/api/runs/') === 0).length;
await pa.runsManager.detail('r1', button);
/* The toggle's contract is "close what is open, without asking the server again".
   (The element stays in the stub's id registry after remove() — the assertion is
   the missing second fetch, which is what the user can observe.) */
out.detail_toggles = {
    refetched: requests.filter((r) => r.url.indexOf('/api/runs/') === 0).length - fetchesBefore,
};
fresh();
answer = { ok: false, error: 'nope' };
doc.absent.add('runs-mgr-detail-rX');
const row2 = doc.createElement('tr');
const btn2 = doc.createElement('button');
btn2.closest = () => row2;
await pa.runsManager.detail('rX', btn2);
out.detail_failure_adds_nothing = { present: !!doc.registry.get('runs-mgr-detail-rX') };

out.node_status_map = {
    done: pa.runsManager.nodeStatusInfo('done'),
    restored: pa.runsManager.nodeStatusInfo('restored'),
    partial: pa.runsManager.nodeStatusInfo('partial'),
    skipped: pa.runsManager.nodeStatusInfo('skipped'),
    failed: pa.runsManager.nodeStatusInfo('failed'),
    running: pa.runsManager.nodeStatusInfo('running'),
    /* A status the front end has never heard of must not render as success. */
    mystery: pa.runsManager.nodeStatusInfo('mystery-vocabulary'),
    empty: pa.runsManager.nodeStatusInfo(''),
};

/* ── exports panel ─────────────────────────────────────────────────── */
fresh();
pa.exportsManager.download('a b.csv');
const frame = doc.body.children[doc.body.children.length - 1];
out.export_download = {
    tag: frame.tagName,
    src: decodeURIComponent(frame.src),
    hidden: frame.style.display,
};
fresh();
pa.exportsManager.view('报告.html');
out.export_view = { url: decodeURIComponent(opened[0]), isDownload: opened[0].indexOf('/api/exports/download') >= 0 };
fresh();
answer = { ok: true };
requests.length = 0;
await pa.exportsManager.remove('a.csv');
out.export_remove = { url: requests[0].url, body: JSON.parse(requests[0].body), refreshed: requests.length };
fresh();
answers.confirm = false;
requests.length = 0;
await pa.exportsManager.remove('a.csv');
out.export_remove_declined = { requested: requests.length };
fresh();
route('/api/exports/delete', { ok: false, error: 'LOCK-REFUSED' });
await pa.exportsManager.remove('a.csv');
out.export_remove_refused = { toasts: toasts.slice() };
out.export_sizing = {
    bytes: pa.exportsManager.size(512),
    kilobytes: pa.exportsManager.size(2048),
    megabytes: pa.exportsManager.size(3 * 1024 * 1024),
    missing: pa.exportsManager.size(undefined),
};
out.export_quoting = {
    quote: pa.exportsManager._quote("it's a \\ test"),
    roundTripSafe: pa.exportsManager._quote("it's") === "it\\'s",
};

/* Every panel row button embeds a name inside `onclick="fn('…')"` — two contexts at
   once. These three escapers were three copies of the JS half only, so a file named
   with a double quote closed its own attribute; they now share one function, and the
   shapes below are what "shared" has to keep paying for. */
out.attrEscaper = {
    quote: pa.exportsManager._quote('a"b'),
    ampersandOnce: pa.datasetManager._quote('a&b') === 'a&amp;b',
    newline: pa.wfFiles._quote('a\nb'),
    stillJsSafe: pa.wfFiles._quote("it's") === "it\\'s",
};

/* ── dataset panel ─────────────────────────────────────────────────── */
fresh();
answers.dialog = '新名字';
answer = { ok: true };
requests.length = 0;
await pa.datasetManager.rename('ds1', 'old.csv');
out.dataset_renamed = {
    url: requests[0].url,
    body: JSON.parse(requests[0].body),
    toasts: toasts.slice(),
    specs: dialogSpecs.slice(),
};
fresh();
answers.dialog = null;
requests.length = 0;
await pa.datasetManager.rename('ds1', 'old.csv');
out.dataset_rename_cancelled = { requested: requests.length };
fresh();
answers.dialog = 'x';
answer = { ok: false, error: 'name taken' };
requests.length = 0;
await pa.datasetManager.rename('ds1', 'old.csv');
out.dataset_rename_refused = { toasts: toasts.slice() };
fresh();
requests.length = 0;
await pa.datasetManager.remove('ds1', 'old.csv', true);
out.dataset_remove_blocked_locally = { requested: requests.length, toasts: toasts.slice() };
fresh();
answers.dialog = true;
answer = { ok: true };
requests.length = 0;
await pa.datasetManager.remove('ds1', 'old.csv', false);
out.dataset_removed = { method: requests[0].method, url: requests[0].url, toasts: toasts.slice() };
fresh();
answers.dialog = false;
requests.length = 0;
await pa.datasetManager.remove('ds1', 'old.csv', false);
out.dataset_remove_declined = { requested: requests.length };

/* 下载 renders the stored table from datasets.db into a file, so it is a download
   route of its own — a navigation would throw away the canvas, and fetchJSON would
   try to parse a CSV. The row must carry the button for every dataset, not only
   exported ones, because a pasted/merged table has no file on disk to link to. */
fresh();
pa.datasetManager._last = [
    { dataset_id: 'd1', name: 'A.csv', source: 'upload', row_count: 2, byte_size: 10, workflows: [] },
];
pa.datasetManager.render();
out.dataset_download_row = { html: id('dataset-mgr-body').innerHTML };
fresh();
pa.datasetManager.download('d1');
const datasetFrame = doc.body.children[doc.body.children.length - 1];
out.dataset_download = {
    tag: datasetFrame.tagName,
    src: decodeURIComponent(datasetFrame.src),
    hidden: datasetFrame.style.display,
};

/* Dataset merge: the bar offers a multi-selection, the request names every chosen
   id, and the server's column refusal is shown verbatim. */
fresh();
pa.datasetManager._last = [
    { dataset_id: 'd1', name: 'A.csv', source: 'upload', row_count: 2, byte_size: 10, workflows: [] },
    { dataset_id: 'd2', name: 'B.csv', source: 'upload', row_count: 3, byte_size: 12, workflows: [] },
];
pa.datasetManager._merge = ['d1', 'd2'];
pa.datasetManager.render();
out.dataset_merge_bar = { html: id('dataset-mgr-body').innerHTML };
answers.dialog = '合并结果';
route('/api/data/merge', {
    ok: true,
    rows: 5,
    dataset: { dataset_id: 'm1', name: '合并结果' },
    columns: ['来源', '标题'],
    sources: [],
});
requests.length = 0;
await pa.datasetManager.mergeSelected();
out.dataset_merge = {
    url: requests[0] ? requests[0].url : '',
    method: requests[0] ? requests[0].method : '',
    body: requests[0] ? JSON.parse(requests[0].body) : null,
    toasts: toasts.slice(),
    specs: dialogSpecs.slice(),
    merge_after: pa.datasetManager._merge.slice(),
};

fresh();
pa.datasetManager._merge = ['d1'];
requests.length = 0;
await pa.datasetManager.mergeSelected();
out.dataset_merge_need_two = { requested: requests.length, toasts: toasts.slice() };

fresh();
pa.datasetManager._merge = ['d1', 'd2'];
answers.dialog = null;
requests.length = 0;
await pa.datasetManager.mergeSelected();
out.dataset_merge_cancelled = { requested: requests.length };

fresh();
pa.datasetManager._merge = ['d1', 'd2'];
answers.dialog = 'x';
route('/api/data/merge', { ok: false, error: 'COLUMNS-DIFFER' });
requests.length = 0;
await pa.datasetManager.mergeSelected();
out.dataset_merge_refused = { toasts: toasts.slice() };

/* A cumulative lineage gets its own reset door on the dataset row and in the
   accumulate node's settings; it is separate from deleting the dataset. */
fresh();
pa.datasetManager._last = [
    {
        dataset_id: 'd1',
        name: '累积A',
        source: 'cumulative',
        row_count: 4,
        byte_size: 10,
        workflows: [],
        lineage: { name: '累积A', version: 3 },
    },
];
pa.datasetManager.render();
out.dataset_lineage_row = { html: id('dataset-mgr-body').innerHTML };
answers.dialog = true;
route('/api/data/lineages/reset', { ok: true, reset: true });
requests.length = 0;
await pa.datasetManager.resetLineage('累积A');
out.dataset_lineage_reset = {
    url: requests[0] ? requests[0].url : '',
    method: requests[0] ? requests[0].method : '',
    body: requests[0] ? JSON.parse(requests[0].body) : null,
    toasts: toasts.slice(),
};

fresh();
answers.dialog = false;
requests.length = 0;
await pa.datasetManager.resetLineage('累积A');
out.dataset_lineage_reset_declined = { requested: requests.length };

/* ── Upload node: attach a saved dataset ─────────────────────────────
   The run executor only needs a valid dataset_id, so selecting a stored file must
   write the same three params a fresh upload writes — and never re-hash or
   re-upload it. A dropdown value off the list shows itself rather than option #0,
   and an id the dropdown never listed falls back to the detail endpoint instead of
   guessing a name. */
fresh();
const pickNode = addCanvasNode('upload', { dataset_id: '', dataset_name: '', row_count: '' });
pa.canvas._settingsNodeId = pickNode;
route('/api/data/datasets', {
    ok: true,
    datasets: [
        { dataset_id: 'dsA', name: 'A.csv', row_count: 5 },
        { dataset_id: 'dsB', name: 'B.csv', row_count: 9 },
    ],
});
await pa.dataNodes.loadDatasetOptions(pickNode);
out.dataset_picker_loaded = {
    cached: Object.keys(pa.dataNodes._datasets).sort(),
    options: id('dataset-pick-' + pickNode).options.map((o) => o.value),
};

/* A cached id attaches with no per-dataset request. */
toasts.length = 0;
requests.length = 0;
pa.dataNodes.pickFromDataset(pickNode, 'dsB');
out.dataset_picker_attach_cached = {
    params: pa.canvas.nodes[pickNode].params,
    detailRequests: requests.filter((r) => /\/api\/data\/datasets\/[^?]/.test(r.url)).length,
    toast: toasts[0],
};

/* An id the dropdown never listed (a node restored before the list loaded) resolves
   through the detail endpoint, not a guess. */
fresh();
const lateNode = addCanvasNode('upload', { dataset_id: '', dataset_name: '', row_count: '' });
pa.canvas._settingsNodeId = lateNode;
route('/api/data/datasets/dsZ', { ok: true, dataset: { dataset_id: 'dsZ', name: 'Z.tsv', row_count: 2 } });
toasts.length = 0;
await pa.dataNodes.pickFromDataset(lateNode, 'dsZ');
await drain();
out.dataset_picker_attach_fallback = {
    params: pa.canvas.nodes[lateNode].params,
    detailUrls: requests.map((r) => r.url).filter((u) => /\/api\/data\/datasets\/[^?]/.test(u)),
    toast: toasts[0],
};

/* The empty placeholder clears the pointer back to "no dataset". */
fresh();
const clrNode = addCanvasNode('upload', { dataset_id: 'dsA', dataset_name: 'A.csv', row_count: 5 });
pa.canvas._settingsNodeId = clrNode;
pa.dataNodes.pickFromDataset(clrNode, '');
out.dataset_picker_cleared = { params: pa.canvas.nodes[clrNode].params };

/* The panel's lineage line ("Output columns: …") is the SERVER's answer, and the answer
   to an Upload node is its dataset's columns. Picking a stored file is the measured case:
   the panel rendered before the server knew the file, so without an immediate diagnostics
   refresh the line stayed "unknown until this node runs" until the page was reloaded. */
fresh();
const lineNode = addCanvasNode('upload', { dataset_id: '', dataset_name: '', row_count: '' });
pa.canvas._settingsNodeId = null;
pa.canvas.editNode(lineNode);
pa.dataNodes._datasets = { dsL: { dataset_id: 'dsL', name: 'L.csv', row_count: 2, columns: ['a'] } };
route('/api/workflow/diagnostics', { ok: true, columns: { [lineNode]: ['姓名', '分数'] }, reads: {} });
pa.dataNodes.pickFromDataset(lineNode, 'dsL');
await drain();
out.upload_lineage_after_pick = {
    html: id('settings-output-cols').innerHTML,
    asked: requests.some((r) => r.url === '/api/workflow/diagnostics'),
};

/* The dropdown is more than a name list once files pile up: it filters, carries each
   file's shape and source, orders most-recently-used first, guides an empty library,
   reveals who reads a file, and copies one pick across the canvas. */
fresh();
const metaNode = addCanvasNode('upload', { dataset_id: '', dataset_name: '', row_count: '' });
pa.canvas._settingsNodeId = metaNode;
pa.dataNodes._datasets = {
    dsOld: { dataset_id: 'dsOld', name: 'old.csv', row_count: 5, columns: ['a'], source: 'upload', last_used_at: '2020-01-01' },
    dsNew: { dataset_id: 'dsNew', name: 'fresh.csv', row_count: 3, columns: ['name', 'score'], source: 'paste', last_used_at: '2026-09-09' },
};
pa.dataNodes.renderDatasetOptions(metaNode);
const metaSel = id('dataset-pick-' + metaNode);
out.dataset_picker_meta = {
    order: metaSel.options.map((o) => o.value),
    freshLabel: (metaSel.options.find((o) => o.value === 'dsNew') || {}).textContent || '',
};
pa.dataNodes.filterDatasets(metaNode, 'fresh');
out.dataset_picker_filter = { values: id('dataset-pick-' + metaNode).options.map((o) => o.value) };
pa.dataNodes.filterDatasets(metaNode, 'zzz');
out.dataset_picker_no_match = {
    values: id('dataset-pick-' + metaNode).options.map((o) => o.value),
    hint: id('dataset-hint-' + metaNode).textContent,
};

fresh();
const emptyNode = addCanvasNode('upload', { dataset_id: '', dataset_name: '', row_count: '' });
pa.canvas._settingsNodeId = emptyNode;
pa.dataNodes._datasets = {};
pa.dataNodes.renderDatasetOptions(emptyNode);
out.dataset_picker_empty = { hint: id('dataset-hint-' + emptyNode).innerHTML };

fresh();
const detNode = addCanvasNode('upload', { dataset_id: 'dsD', dataset_name: 'd.csv', row_count: 7 });
pa.canvas._settingsNodeId = detNode;
pa.dataNodes._datasets = {
    dsD: { dataset_id: 'dsD', name: 'd.csv', row_count: 7, columns: ['x', 'y', 'z'], source: 'analysis', workflows: ['WF1'] },
};
// The rendered panel ships the details box hidden; mirror that so a toggle reveals it.
id('dataset-detail-' + detNode).style.display = 'none';
pa.dataNodes.toggleDatasetDetail(detNode);
out.dataset_detail = {
    html: id('dataset-detail-' + detNode).innerHTML,
    shown: id('dataset-detail-' + detNode).style.display,
    nodeId: detNode,
};

fresh();
const apSrc = addCanvasNode('upload', { dataset_id: 'dsA', dataset_name: 'A.csv', row_count: 2 });
const apDst = addCanvasNode('upload', { dataset_id: '', dataset_name: '', row_count: '' });
pa.canvas._settingsNodeId = apSrc;
toasts.length = 0;
pa.dataNodes.applyToOtherUploadNodes(apSrc);
out.dataset_apply_others = { dst: pa.canvas.nodes[apDst].params, toast: toasts[toasts.length - 1] };
fresh();
const apLone = addCanvasNode('upload', { dataset_id: 'dsA', dataset_name: 'A.csv', row_count: 2 });
toasts.length = 0;
pa.dataNodes.applyToOtherUploadNodes(apLone);
out.dataset_apply_none = { toast: toasts[toasts.length - 1] };

/* A deleted file is a visible break, not a silent empty node. */
fresh();
const refNode = addCanvasNode('upload', { dataset_id: 'gone', dataset_name: 'gone.csv', row_count: 1 });
route('/api/data/datasets', { ok: true, datasets: [] });
await pa.dataNodes.reconcileDatasets();
out.dataset_reconcile_missing = {
    params: pa.canvas.nodes[refNode].params,
    flag: pa.canvas.nodes[refNode]._datasetMissing === true,
    cls: pa.canvas._nodeEl(refNode).classList.contains('node-missing'),
};

/* ── edit-time diagnostics: server verdicts, output columns, cost ─────
   The backend answers the columns AND every problem; recompute() merges the
   step-contract problems with that answer and paints. The browser never diffs
   reads against columns — a server validation entry is the only source of a
   missing-column badge. */
fresh();
const dUp = addCanvasNode('upload', { dataset_id: 'd1', dataset_name: 'a.csv', row_count: 3 });
const dProc = addCanvasNode('process', { operation: 'clean', text_column: '正文' });
const dChart = addCanvasNode('visualize', { chart_type: 'topic_map', x_field: 'pc1', y_field: 'pc2', label_field: 'topic', value_field: 'ghost_col' });
pa.canvas.connections = [{ from: dUp, to: dProc }, { from: dProc, to: dChart }];
pa.Diagnostics._columns = {
    [dUp]: ['正文', '评论数'],
    [dProc]: ['正文', '评论数', 'action', 'cleaned_text'],
    [dChart]: null,
};
const dMissing = ['图表缺列：ghost_col', '图表缺列：pc1'];
pa.Diagnostics._validation = { messages: dMissing.slice(), perNode: { [dChart]: dMissing.slice() } };
pa.Diagnostics.recompute();
out.diagnostics_missing_column = {
    chartInvalid: pa.canvas._nodeEl(dChart).classList.contains('node-invalid'),
    chartBadgeShown: pa.canvas._nodeEl(dChart).querySelector('.node-validate-badge').style.display !== 'none',
    chartTitle: pa.canvas._nodeEl(dChart).querySelector('.node-validate-badge').title,
    procInvalid: pa.canvas._nodeEl(dProc).classList.contains('node-invalid'),
    outputCols: pa.Diagnostics.outputColumns(dUp),
};

/* Columns alone never invent a problem: with no server entry the node stays clean,
   even when the upstream's shape is unknown (a crawl before its first run). */
fresh();
const dSrc = addCanvasNode('source', { platform: 'zhihu', collect: 'posts' });
const dChart2 = addCanvasNode('visualize', { chart_type: 'bar', x_field: 'anything', y_field: 'nope' });
pa.canvas.connections = [{ from: dSrc, to: dChart2 }];
pa.Diagnostics._columns = { [dSrc]: null, [dChart2]: null };
pa.Diagnostics._validation = { messages: [], perNode: {} };
pa.Diagnostics.recompute();
out.diagnostics_unknown_upstream_no_flag = {
    chartInvalid: pa.canvas._nodeEl(dChart2).classList.contains('node-invalid'),
};

/* A config problem (an upload with no file) badges from the server's diagnostics payload. */
fresh();
const badUp = addCanvasNode('upload', { dataset_id: '', dataset_name: '', row_count: '' });
pa.Diagnostics._columns = {}; pa.Diagnostics._reads = {};
pa.Diagnostics._validation = { messages: ['p1', 'p2'], perNode: { [badUp]: ['p1', 'p2'] } };
pa.Diagnostics.recompute();
out.diagnostics_config_badge = {
    invalid: pa.canvas._nodeEl(badUp).classList.contains('node-invalid'),
    badgeText: pa.canvas._nodeEl(badUp).querySelector('.node-validate-badge').textContent,
};

/* Cost: rows come from the node's target_count (matrix default when absent); an
   llm-mode analyzer adds one call per row; a comment crawl with no limit is unbounded. */
fresh();
const cs = addCanvasNode('source', { platform: 'zhihu', collect: 'posts', target_count: '80' });
const cp = addCanvasNode('process', { operation: 'sentiment', mode: 'llm', text_column: '正文' });
pa.canvas.connections = [{ from: cs, to: cp }];
out.diagnostics_cost = pa.estimateCost();
fresh();
const cc = addCanvasNode('comment', { urls: 'http://x/1\nhttp://x/2', comment_limit: '0' });
out.diagnostics_cost_unbounded = pa.estimateCost();

/* A label node may be the analysis node's OWN operation (the shape the canvas saves), not
   only a step inside p.steps — the bug this pins: such a node added 0 to the estimate. The
   row-flow model over-counts it (upstream table, not the few topic rows), so label_max_topics
   caps the calls: 500 upstream rows, cap 12 -> 12. */
fresh();
const tlSrc = addCanvasNode('source', { platform: 'zhihu', collect: 'posts', target_count: '500' });
const tlNode = addCanvasNode('analysis', { operation: 'topic_label', label_max_topics: '12' });
pa.canvas.connections = [{ from: tlSrc, to: tlNode }];
out.diagnostics_cost_top_level_label = pa.estimateCost();

/* cluster_label as the node's own operation caps by cluster_max_groups (40), not a flat 30. */
fresh();
const clSrc = addCanvasNode('source', { platform: 'zhihu', collect: 'posts', target_count: '900' });
const clNode = addCanvasNode('analysis', { operation: 'cluster_label', cluster_max_groups: '40' });
pa.canvas.connections = [{ from: clSrc, to: clNode }];
out.diagnostics_cost_top_level_cluster = pa.estimateCost();

/* cluster_review is the third paid label step: one call per cluster, so its own cap
   (review_max_groups) bounds it and a 2000-row upstream table must not. */
fresh();
const rvSrc = addCanvasNode('source', { platform: 'zhihu', collect: 'posts', target_count: '2000' });
const rvNode = addCanvasNode('analysis', { operation: 'cluster_review', review_max_groups: '18' });
pa.canvas.connections = [{ from: rvSrc, to: rvNode }];
out.diagnostics_cost_cluster_review = pa.estimateCost();

/* The pre-existing p.steps shape still contributes, capped by the step's own max. */
fresh();
const stSrc = addCanvasNode('source', { platform: 'zhihu', collect: 'posts', target_count: '60' });
const stNode = addCanvasNode('analysis', { steps: [{ op: 'topic_label', label_max_topics: '5' }] });
pa.canvas.connections = [{ from: stSrc, to: stNode }];
out.diagnostics_cost_step_label = pa.estimateCost();

/* An empty label node (no upstream rows) is 0, not a guessed cap. */
fresh();
const emNode = addCanvasNode('analysis', { operation: 'topic_label', label_max_topics: '30' });
out.diagnostics_cost_label_no_rows = pa.estimateCost();

/* clean's declared default mode is llm: a blank box is one call per row, not zero. */
fresh();
const cdSrc = addCanvasNode('source', { platform: 'zhihu', collect: 'posts', target_count: '30' });
const cdNode = addCanvasNode('process', { operation: 'clean' });
pa.canvas.connections = [{ from: cdSrc, to: cdNode }];
out.diagnostics_cost_clean_default = pa.estimateCost();

/* ── lexicon manager panel: render, add, filter ────────────────────── */
fresh();
route('/api/lexicon', {
    ok: true,
    entries: [{ term: '哈哈', kind: 'stopword' }, { term: '么么哒', kind: 'stopword' }],
    counts: { stopword: 2, userdict: 0 },
});
pa.lexiconManager._kind = 'stopword';
await pa.lexiconManager.refresh();
const lexHtml = id('lexicon-body').innerHTML;
out.lexicon_render = {
    hasChips: lexHtml.indexOf('lexicon-chip') >= 0,
    showsTerms: lexHtml.indexOf('哈哈') >= 0 && lexHtml.indexOf('么么哒') >= 0,
    hasTabs: lexHtml.indexOf('Stop words') >= 0 && lexHtml.indexOf('Domain terms') >= 0,
};
requests.length = 0;
answers.dialog = '新词, 另一个词';
await pa.lexiconManager.add();
const addReq = requests.find((r) => r.url === '/api/lexicon' && r.method === 'POST');
out.lexicon_add = { posted: !!addReq, body: addReq ? JSON.parse(addReq.body) : null };
pa.lexiconManager.setFilter('哈哈');
const filtHtml = id('lexicon-body').innerHTML;
out.lexicon_filter = { showsHa: filtHtml.indexOf('哈哈') >= 0, hidesMe: filtHtml.indexOf('么么哒') < 0 };

/* ── 清空: the three bulk buttons ──────────────────────────────────────
   A bulk delete is the one action here whose mistake cannot be noticed row by row,
   so each is pinned on four things: it asks first, an answer of "no" sends nothing,
   the request carries the explicit confirm the endpoint refuses without, and the
   panel reloads afterwards so what the user sees matches what the server did. */
fresh();
answers.confirm = false;
requests.length = 0;
await pa.runsManager.clearAll();
out.runs_clear_declined = { requested: requests.length };
fresh();
answers.confirm = true;
requests.length = 0;
toasts.length = 0;
await pa.runsManager.clearAll();
out.runs_clear = {
    url: requests[0].url,
    method: requests[0].method,
    body: JSON.parse(requests[0].body),
    /* ONE clear call, whatever else a refresh re-reads: a loop over per-row deletes
       would look identical here and be the wrong implementation. */
    clears: requests.filter((r) => r.url.indexOf('/api/runs/clear') >= 0).length,
    reloaded: requests.some((r) => r.url.indexOf('/api/runs/list') >= 0),
    toast: toasts[0],
};
fresh();
route('/api/runs/clear', { ok: false, error: '需要 confirm' });
requests.length = 0;
toasts.length = 0;
await pa.runsManager.clearAll();
out.runs_clear_refused = { toasts: toasts.slice(), reloaded: requests.some((r) => r.url.indexOf('/api/runs/list') >= 0) };

fresh();
answers.confirm = false;
requests.length = 0;
await pa.exportsManager.clearAll();
out.exports_clear_declined = { requested: requests.length };
fresh();
requests.length = 0;
toasts.length = 0;
await pa.exportsManager.clearAll();
out.exports_clear = {
    url: requests[0].url,
    body: JSON.parse(requests[0].body),
    clears: requests.filter((r) => r.url.indexOf('/api/exports/clear') >= 0).length,
    reloaded: requests.some((r) => r.url.indexOf('/api/exports/tree') >= 0),
    toast: toasts[0],
};
fresh();
route('/api/exports/clear', { ok: false, error: '正在运行' });
requests.length = 0;
toasts.length = 0;
await pa.exportsManager.clearAll();
out.exports_clear_refused = { toasts: toasts.slice() };

fresh();
answers.dialog = false;
requests.length = 0;
await pa.datasetManager.clearAll();
out.datasets_clear_declined = { requested: requests.length };
fresh();
answers.dialog = true;
requests.length = 0;
toasts.length = 0;
await pa.datasetManager.clearAll();
out.datasets_clear = {
    url: requests[0].url,
    /* The boolean, not the text '1': the endpoint reads it as a switch, and a body that
       sent '1' would silently mean "sweep orphans only" while the toast claimed a wipe. */
    body: JSON.parse(requests[0].body),
    reloaded: requests.some((r) => r.url.indexOf('/api/data/datasets') >= 0),
    toast: toasts[0],
};
fresh();
route('/api/data/clear', { ok: false, error: '存储不可用' });
/* This panel's dialog answers with a real boolean, so the stub cannot infer "pressed the
   confirm button" from the first value-bearing button (the 取消 one carries `false`, which
   is a value). Every dataset scenario states the click outright. */
answers.dialog = true;
requests.length = 0;
toasts.length = 0;
await pa.datasetManager.clearAll();
out.datasets_clear_refused = { toasts: toasts.slice() };

/* ── workflow-file panel (#115) ────────────────────────────────────── */
fresh();
answers.dialog = '新名字';
answer = { ok: true, name: '新名字' };
pa.workflow.currentFile = 'old';
requests.length = 0;
await pa.wfFiles.rename('old');
out.wf_renamed = {
    url: requests[0].url,
    body: JSON.parse(requests[0].body),
    /* The canvas that was open under the old stem must re-bind to the new one,
       or the next 保存 recreates the file the user just renamed away. */
    currentFile: pa.workflow.currentFile,
    specs: dialogSpecs.slice(),
};
fresh();
answers.dialog = null;
requests.length = 0;
await pa.wfFiles.rename('old');
out.wf_rename_cancelled = { requested: requests.length };
fresh();
/* The dialog is pre-filled with the current name, so "answered with the same
   word" is the user pressing 重命名 without editing — not a rename to itself,
   which the backend refuses with 400 for a reason the panel already knows. */
answers.dialog = 'old';
requests.length = 0;
await pa.wfFiles.rename('old');
out.wf_rename_unchanged = { requested: requests.length };
fresh();
answers.dialog = 'x';
answer = { ok: false, error: 'name taken: x' };
requests.length = 0;
await pa.wfFiles.rename('old');
out.wf_rename_refused = { toasts: toasts.slice(), currentFile: pa.workflow.currentFile };
fresh();
answers.dialog = 'x';
pa.RunState.running = true;
requests.length = 0;
await pa.wfFiles.rename('old');
out.wf_rename_while_running = { requested: requests.length, toasts: toasts.slice() };
fresh();
answers.dialog = true;
answer = { ok: true };
requests.length = 0;
await pa.wfFiles.remove('old');
out.wf_removed = { method: requests[0].method, url: requests[0].url, body: JSON.parse(requests[0].body) };
fresh();
answers.dialog = false;
requests.length = 0;
await pa.wfFiles.remove('old');
out.wf_remove_declined = { requested: requests.length };
/* A LOCKED workflow is refused with the server's own reason in the body; the toast must
   carry that reason ("已被锁定…"), not a bare generic 删除失败 and never a false success. */
fresh();
answers.dialog = true;
answer = { ok: false, error: 'LOCK-REFUSED' };
requests.length = 0;
toasts.length = 0;
await pa.wfFiles.remove('locked-file');
out.wf_remove_locked = { toasts: toasts.slice(), requested: requests.length };
fresh();
/* An empty canvas has nothing to lose, so opening must not stop to ask. */
route('/api/workflow/load', { ok: true, workflow: { nodes: [], connections: [] } });
requests.length = 0;
await pa.wfFiles.open('saved');
out.wf_open_empty_canvas = {
    asked: dialogSpecs.length,
    url: requests.filter((r) => r.url.indexOf('/api/workflow/load') === 0).map((r) => r.url)[0],
    currentFile: pa.workflow.currentFile,
};
fresh();
addCanvasNode('upload');
answers.dialog = false;
requests.length = 0;
await pa.wfFiles.open('saved');
out.wf_open_declined = { asked: dialogSpecs.length, requested: requests.length };
fresh();
addCanvasNode('upload');
answers.dialog = true;
route('/api/workflow/load', { ok: true, workflow: { nodes: [], connections: [] } });
requests.length = 0;
await pa.wfFiles.open('saved');
out.wf_open_accepted = {
    asked: dialogSpecs.length,
    urls: requests.filter((r) => r.url.indexOf('/api/workflow/load') === 0).map((r) => r.url),
    currentFile: pa.workflow.currentFile,
};
fresh();
pa.RunState.running = true;
requests.length = 0;
await pa.wfFiles.open('saved');
out.wf_open_while_running = { requested: requests.length, toasts: toasts.slice() };

/* ── processes panel ───────────────────────────────────────────────── */
fresh();
id('processes-panel').classList.add('open');
answer = {
    running: true,
    /* `ident` is what the Kill button posts, and the server sends it for every
       thread — leaving it out would render a dead button and blame the panel. */
    threads: [
        { name: 'MainThread', alive: true, daemon: false, ident: 1 },
        { name: 'run', alive: true, daemon: false, ident: 2 },
        { name: 'ThreadPoolExecutor-0_0', alive: true, daemon: true, ident: 3 },
        { name: 'selenium-idle', alive: false, daemon: true, ident: 4 },
    ],
    active_crawlers: 2,
    stop_requested: false,
};
requests.length = 0;
pa.processesPoll();
await new Promise((resolve) => setImmediate(resolve));
const proc = id('processes-output');
out.processes = {
    fetched: requests.map((r) => r.url),
    html: proc.innerHTML,
    mentionsEveryThread: ['MainThread', 'run', 'ThreadPoolExecutor-0_0', 'selenium-idle'].every((name) => proc.innerHTML.indexOf(name) >= 0),
    /* MainThread and the run thread are never killable: taking them down takes the
       server with them. */
    killButtons: (proc.innerHTML.match(/killProcess/g) || []).length,
};
fresh();
id('processes-panel');
requests.length = 0;
pa.processesPoll();
await new Promise((resolve) => setImmediate(resolve));
out.processes_closed_panel_fetches_nothing = { requested: requests.length };

fresh();
answer = { ok: true, message: 'killed' };
requests.length = 0;
const killBtn = doc.createElement('button');
killBtn.dataset.ident = '12345';
pa.killProcess(killBtn);
await new Promise((resolve) => setImmediate(resolve));
out.kill = { url: requests[0].url, method: requests[0].method, body: JSON.parse(requests[0].body), toasts: toasts.slice() };
fresh();
requests.length = 0;
const noIdent = doc.createElement('button');
noIdent.dataset.ident = '';
pa.killProcess(noIdent);
out.kill_without_ident = { requested: requests.length };
fresh();
route('/api/workflow/processes/kill', { ok: false, error: 'permission denied' });
toasts.length = 0;
const denied = doc.createElement('button');
denied.dataset.ident = '9';
pa.killProcess(denied);
await new Promise((resolve) => setImmediate(resolve));
out.kill_refused = { toasts: toasts.slice() };

/* ── top bar writes ────────────────────────────────────────────────── */
fresh();
/* In the browser the bar and its button carry the class together; toggling one
   without the other would make the second press look broken. */
id('top-menu').classList.add('pinned');
id('pin-btn').classList.add('pinned');
pa.canvas.init();
pa.togglePin();
out.unpinned = {
    menuPinned: id('top-menu').classList.contains('pinned'),
    buttonPinned: id('pin-btn').classList.contains('pinned'),
    aria: id('pin-btn').getAttribute('aria-pressed'),
    draft: JSON.parse(sandbox.localStorage.getItem('crawler_settings')).menuPinned,
};
pa.togglePin();
out.repinned = {
    aria: id('pin-btn').getAttribute('aria-pressed'),
    menuPinned: id('top-menu').classList.contains('pinned'),
    buttonPinned: id('pin-btn').classList.contains('pinned'),
};

fresh();
const swatchA = doc.createElement('span');
swatchA.className = 'bar-bg-dot active';
swatchA.dataset.bg = 'bg-grid';
const swatchB = doc.createElement('span');
swatchB.className = 'bar-bg-dot';
swatchB.dataset.bg = 'bg-dots';
doc.body.appendChild(swatchA);
doc.body.appendChild(swatchB);
doc.body.classList.add('bg-grid');
pa.canvas.init();
pa.setBg('bg-dots', swatchB);
out.background_switched = {
    bodyClasses: Array.from(doc.body._classes).filter((c) => c.startsWith('bg-')),
    previousCleared: swatchA.classList.contains('active') === false,
    nowMarked: swatchB.classList.contains('active'),
    draft: JSON.parse(sandbox.localStorage.getItem('crawler_settings')).bg,
};

fresh();
pa.canvas.init();
const nodeForLabel = pa.canvas.addNode('source', 0, 0);
doc.body.dataset.lang = 'zh';
pa.setLang('en');
await new Promise((resolve) => setImmediate(resolve));
out.language_switched = {
    tag: doc.body.dataset.lang,
    toasts: toasts.slice(),
    draft: JSON.parse(sandbox.localStorage.getItem('crawler_settings')).lang,
    stampedNodes: Object.keys(pa.canvas.nodes).length,
    nodeLabel: pa.canvas.nodes[nodeForLabel] ? pa.canvas.nodes[nodeForLabel].el.querySelector('.node-title').textContent : '',
};
doc.body.dataset.lang = 'zh';
pa.setLang('zh');
out.language_back = { tag: doc.body.dataset.lang };

/* ── one press, one toast ────────────────────────────────────────────── */
/* Two source nodes with nothing typed in: the validator has two separate things to
   say, and the user has to hear both. Looping `showToast` over them printed only the
   last (one element, text replaced each time), so a canvas with N problems needed N
   presses of 执行 to discover them one at a time. The gate is the server's now, so the
   harness seeds its answer. */
fresh();
addCanvasNode('source', { platform: 'zhihu', collect: 'posts', keyword: '' });
addCanvasNode('source', { platform: 'weibo', collect: 'posts', keyword: '' });
route('/api/workflow/validate', { ok: true, messages: ['问题一', '问题二'], perNode: {} });
requests.length = 0;
await pa.workflow.execute();
await drain();
out.two_problems_one_toast = {
    toasts: toasts.slice(),
    started: requests.filter((r) => r.url.indexOf('/api/workflow/execute') === 0).length,
};

/* The same button on a canvas with exactly ONE problem: the list header would be
   scaffolding around a sentence that already names the node. */
fresh();
addCanvasNode('output', { operation: 'save', format: 'csv', filename: 'a.csv' });
route('/api/workflow/validate', { ok: true, messages: ['唯一问题'], perNode: {} });
requests.length = 0;
await pa.workflow.execute();
await drain();
out.one_problem_plain_toast = { toasts: toasts.slice() };

/* ── the language switch must reach the tables that JS builds ──────────── */
/* Both panels write their header row from the catalogue in JS, so `I18n.apply()`
   re-stamps the static page around them and leaves the table in the old language
   until the panel is closed and opened again — the headers and every status word in
   the row are catalogue text, so half the UI kept speaking the previous language. */
fresh();
route('/api/data/datasets', {
    ok: true,
    datasets: [
        { id: 'd1', name: 'a.csv', source: 'upload', row_count: 3, column_count: 2, size_bytes: 1234, used_by: [] },
    ],
});
route('/api/history/series', { ok: true, rows: [], workflow_names: [] });
id('dataset-panel').classList.add('open');
/* The workflow-file table is the third JS-built surface, and it is fed here rather
   than by the flip below: the thing under test is that `setLang` repaints a table the
   panel already holds, not that it can re-read the disk. */
route('/api/workflow/list', {
    ok: true,
    workflows: [{ name: '日报', nodes: 2, labels: ['日报'], size: 120, mtime: 1760000000, broken: false }],
});
sandbox.setLang('zh');
await pa.datasetManager.refresh();
id('workflows-panel').classList.add('open');
await pa.wfFiles.refresh();
const builtinHeaders = () => ({
    /* `innerHTML` is the string the product assigned (the stub keeps it verbatim and
       also parses it into children); `textContent` does not aggregate children. */
    dataset: id('dataset-mgr-body').innerHTML,
    workflows: id('workflows-mgr-body').innerHTML,
});
const beforeFlip = builtinHeaders();
sandbox.setLang('en');
await drain();
out.language_reaches_builtin_tables = { before: beforeFlip, after: builtinHeaders() };

/* #182 — the lock control. Toggling posts the panel+key+state to /api/locks and the
   cache flips; the next export row must then render its lock button as engaged
   (locked class + aria-pressed=true), which is the whole user-visible promise. */
fresh();
route('/api/locks', { ok: true, locks: ['keep.csv'] });
requests.length = 0;
await sandbox.onLockToggle('exports', 'keep.csv');
const lockReq = requests.filter((r) => r.url === '/api/locks');
pa.exportsManager._groups = [
    {
        id: '',
        label: 'run',
        kind: 'run',
        created_at: '',
        files: [{ name: 'keep.csv', kind: 'csv', size: 10, mtime: 1760000000, downloadable: true }],
    },
];
pa.exportsManager.render();
const lockRowHtml = id('exports-mgr-body').innerHTML;
const unlockedBtn = sandbox.lockButtonHtml('runs', 'not-locked-key');
out.lock = {
    toggleMethod: lockReq.map((r) => r.method)[0],
    toggleBody: lockReq.length ? JSON.parse(lockReq[0].body) : null,
    cacheLocked: sandbox.Locks.isLocked('exports', 'keep.csv'),
    rowShowsLocked: lockRowHtml.indexOf('runs-mgr-btn lock locked') >= 0,
    rowAriaPressed: lockRowHtml.indexOf('aria-pressed="true"') >= 0,
    // The glyph must be a drawn SVG (inherits the page colour), never the fixed-colour
    // Unicode padlock emoji — which is why 🔒/🔓 had to go (#196).
    lockedIsSvg: lockRowHtml.indexOf('class="lock-svg"') >= 0,
    lockedNoEmoji: !/[🔒🔓]/.test(lockRowHtml),
    unlockedIsSvg: unlockedBtn.indexOf('class="lock-svg"') >= 0,
    unlockedNoEmoji: !/[🔒🔓]/.test(unlockedBtn),
    unlockedOpen: unlockedBtn.indexOf('M8 11V8a4 4 0 0 1 7.6') >= 0,
    lockedClosed: lockRowHtml.indexOf('M8 11V8a4 4 0 0 1 8 0v3') >= 0,
};

/* The dataset 来源 cell holds a stored CODE (upload / paste / analysis), not display
   text; the panel must print the catalogue label, and an unknown code must show raw
   rather than a fabricated translation. */
fresh();
sandbox.setLang('zh');
out.dataset_source_labels = {
    upload: pa.datasetManager._sourceLabel('upload'),
    paste: pa.datasetManager._sourceLabel('paste'),
    analysis: pa.datasetManager._sourceLabel('analysis'),
    import: pa.datasetManager._sourceLabel('import'),
    merge: pa.datasetManager._sourceLabel('merge'),
    unknown: pa.datasetManager._sourceLabel('mystery'),
    empty: pa.datasetManager._sourceLabel(''),
};
sandbox.setLang('en');
out.dataset_source_labels_en = pa.datasetManager._sourceLabel('upload');

/* ── the project folder ─────────────────────────────────────────────
 * Opening a project is one server binding shared with `cixi project open`, so the panel
 * must send exactly what was typed and nothing else; a refused open (a run is in flight)
 * must say WHY in the page's language instead of echoing the server's English. */
fresh();
answers.dialog = 'D:/papers/paper';
route('/api/projects/open', { ok: true, active: true, name: 'paper', workflows: 2 });
route('/api/projects/status', { ok: true, active: true, name: 'paper' });
route('/api/workflow/list', { ok: true, workflows: [] });
requests.length = 0;
await pa.wfFiles.openProjectDir();
await drain();
out.project_open_ok = {
    body: sentTo('/api/projects/open'),
    urls: requests.map((r) => r.url),
    chip: id('wf-project-active').textContent,
    toasts: toasts.slice(),
};

fresh();
answers.dialog = 'D:/papers/paper';
route('/api/projects/open', { ok: false, key: 'project.busy', error: 'a run is in flight' });
requests.length = 0;
await pa.wfFiles.openProjectDir();
await drain();
out.project_open_busy = {
    posted: requests.filter((r) => r.url === '/api/projects/open').length,
    toasts: toasts.slice(),
    /* `I18n` is a top-level `const` in the loaded module, not a sandbox property; a new
       script in the same realm still sees it. */
    expected: vm.runInContext('I18n.t("wfDir.busy")', sandbox),
};

process.stdout.write(JSON.stringify(out));
