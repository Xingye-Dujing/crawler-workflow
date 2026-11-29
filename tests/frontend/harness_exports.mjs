/* Renders the export-artefact table with the REAL exportsManager (workflow.js).
 *
 * This panel is the one place a filename is both shown and handed back to the
 * server, so the things worth pinning are: a `.py` in the export folder gets no
 * download button (the backend refuses it too — the rule must not live only in
 * the UI), a name carrying a quote or a backslash must survive both the HTML
 * attribute and the JS string literal it is embedded in, sizes must be human
 * readable, and an empty folder must read as empty rather than as an error.
 *
 * The 生成报告 button is driven here too, because what it decides is what gets
 * POSTed: the dialog's three outcomes (create / create with the AI paragraph /
 * cancel) have to produce two different payloads and one request fewer.
 *
 * Usage: node harness_exports.mjs <workflow.js> <exports.json>
 */
import fs from 'node:fs';
import vm from 'node:vm';

import { baseSandbox, fixWindow } from './harness_dom.mjs';
import { sourceOf } from './companions.mjs';

const src = sourceOf(process.argv[2]);
const payload = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));

const I18n = {
    lang: 'en',
    dict: {
        en: {
            'exportsMgr.empty': 'EMPTY',
            'exportsMgr.summary': '{files} file(s), {size} in total',
            'exportsMgr.colName': 'File',
            'exportsMgr.colKind': 'Kind',
            'exportsMgr.kind.run': 'Run',
            'exportsMgr.kind.legacy': 'Legacy',
            'exportsMgr.kind.manual': 'Manual',
            'exportsMgr.kind.folder': 'Folder',
            'exportsMgr.kind.report': 'Report',
            'exportsMgr.kind.csv': 'CSV',
            'exportsMgr.kind.json': 'JSON',
            'exportsMgr.kind.other': 'Other',
            'exportsMgr.kind.part': 'Part',
            'exportsMgr.colSize': 'Size',
            'exportsMgr.colModified': 'Modified',
            'exportsMgr.download': 'Download',
            'exportsMgr.view': 'VIEW',
            'exportsMgr.report': 'REPORT',
            'exportsMgr.reportHint': 'HINT',
            'exportsMgr.reportPlaceholder': 'PLACEHOLDER',
            'exportsMgr.reportGo': 'CREATE',
            'exportsMgr.reportAi': 'CREATE-AI',
            'exportsMgr.reportLatex': 'PAPER',
            'exportsMgr.reportLatexNoRun': 'NO-RUN',
            'exportsMgr.reportLatexWorking': 'WORKING',
            'exportsMgr.reportLatexDone': 'PAPERDONE',
            'exportsMgr.reportLatexFailed': 'PAPERFAILED',
            'exportsMgr.reportTCharts': 'CHARTS',
            'exportsMgr.reportTTables': 'TABLES',
            'exportsMgr.reportTFacts': 'FACTS',
            'exportsMgr.reportRows': 'ROWS',
            'exportsMgr.reportDone': 'DONE',
            'exportsMgr.reportFailed': 'FAILED',
            'exportsMgr.remove': 'Delete',
            'exportsMgr.confirmRemove': 'CONFIRM-REMOVE',
            'exportsMgr.removeDone': 'DELETED',
            'exportsMgr.removeFailed': 'DELETEFAILED',
            'exportsMgr.loadFailed': 'LOADFAILED',
            'dialog.cancel': 'CANCEL',
        },
        zh: {},
    },
    has(k) {
        return Object.prototype.hasOwnProperty.call(this.dict.en, k);
    },
    t(k) {
        return this.dict.en[k] || k;
    },
};

/* Everything the report button touches that is not workflow.js's own logic.
   The dialog answer is set per scenario, because the same method has to be
   proven to distinguish "create", "create with the AI paragraph" and "cancel". */
const captured = { dialogs: [], posts: [], opens: [], toasts: [] };
/* One map for the whole harness: the POST and the later poll are two fetch calls. */
const completedJobs = new Map();
let jobSeq = 0;
const dialogAnswer = { value: null };
/* A multi-dialog method (smart clear: pick run → confirm) needs a DIFFERENT answer for each
   call; the queue feeds them in order and falls back to the single `dialogAnswer.value` for the
   one-dialog methods, so the existing report / remove scenarios are untouched. */
const dialogQueue = [];

const sandbox = baseSandbox();
/* In this DOM stub ``window`` *is* the sandbox object, so the globals the report
   button reaches for have to be assigned onto that same object — spreading it
   into a new one would leave ``window`` pointing at the original and
   ``window.open`` would be undefined inside the script. */
Object.assign(sandbox, {
    I18n,
    canvas: { nodes: {}, connections: [] },
    RunState: { running: false },
    fetch: (url, options) => {
        const body = options && options.body ? JSON.parse(options.body) : null;
        if (body) {
            captured.posts.push({ url, method: options.method, lang: options.headers['X-Lang'], body });
        }
        /* Report and Paper are background jobs now: the POST answers an id, the poll answers
           the body. The harness keeps the old direct bodies as the job's result. */
        const asJob = (result) => {
            const id = `doc-job-${++jobSeq}`;
            completedJobs.set(id, result);
            return { ok: true, job: { id, state: 'running' } };
        };
        if (String(url).indexOf('/api/jobs/') >= 0) {
            const raw = String(url).split('/api/jobs/')[1].split('?')[0];
            /* The sandbox's encodeURIComponent is a marker for download assertions; a job id
               is safe, so unwrap the marker instead of missing the map. */
            const id = raw.replace(/^ENC\((.*)\)$/, '$1');
            return Promise.resolve({
                json: () => Promise.resolve({ ok: true, job: { id, state: 'done', result: completedJobs.get(id) } }),
            });
        }
        let answer;
        if (!body && url.indexOf('/api/exports/ledger') >= 0) {
            answer = { ok: true, ledger: payload.ledger || [] };
        } else if (!body && url.indexOf('studio-images') >= 0) {
            answer = { ok: true, images: [{ name: 'scatter-abc.png', size: 100, mtime: 1 }] };
        } else if (body && url.indexOf('/clear-run-parts') >= 0) {
            // checked before /clear-run: the shorter substring also matches the longer route.
            answer = { ok: true, removed: 2, skipped_locked: 0, missing: 0, requested: 2, run_id: body.run_id, node_id: body.node_id };
        } else if (body && url.indexOf('/clear-run') >= 0) {
            answer = { ok: true, removed: 4, skipped_locked: 1, missing: 0, requested: 5, run_id: body.run_id };
        } else if (body && url.indexOf('/clear-name') >= 0) {
            // 依据名字清除该批分片: a batch of shards gone, one 固定 kept.
            answer = { ok: true, removed: 2, skipped_locked: 1, missing: 0, requested: 3, name: body.name };
        } else if (body && url.indexOf('/report/latex') >= 0) {
            answer = asJob({ ok: true, name: 'report-x.pdf', tex: 'report-x.tex', figures: 2, tables: 2 });
        } else if (body && url.indexOf('/report/generate') >= 0) {
            answer = asJob({ ok: true, name: 'report-x.html' });
        } else if (body) {
            answer = { ok: true, name: 'report-x.html' };
        } else {
            answer = {
                ok: true,
                groups: [{ id: '', label: 'run', kind: 'run', created_at: '', files: payload.exports }],
                files: payload.files,
                bytes: payload.bytes,
            };
        }
        return Promise.resolve({ json: () => Promise.resolve(answer) });
    },
    setTimeout: () => {},
    encodeURIComponent: (value) => `ENC(${value})`,
    open: (url) => captured.opens.push(url),
    confirm: () => true,
    LLMSettings: { payload: () => ({ provider: 'ollama', model: 'm', api_key: '' }) },
});
vm.createContext(sandbox);
fixWindow(vm, sandbox);
vm.runInContext(src + '\n;globalThis.__ex = { exportsManager };', sandbox);
const { exportsManager } = sandbox.__ex;
/* Assigned after the script ran: workflow.js declares showToast and showDialog
   itself, and a function declaration in the script wins over anything seeded
   into the context beforehand. The two are what this harness observes. */
sandbox.showToast = (msg) => captured.toasts.push(String(msg));
sandbox.showDialog = (opts) => {
    captured.dialogs.push(opts);
    /* A one-step dialog answers from `dialogAnswer.value`; a multi-step one (the smart-clear
       pair: pick a run, then confirm) pops a QUEUE so each call gets its own scripted reply. */
    const next = dialogQueue.length ? dialogQueue.shift() : dialogAnswer.value;
    return Promise.resolve(next);
};

exportsManager._groups = [
    { id: '', label: 'run', kind: 'run', created_at: '', files: payload.exports },
];
exportsManager._totals = { files: payload.files, bytes: payload.bytes };
exportsManager.render();

const html = sandbox.__byId('exports-mgr-body').innerHTML;
const out = {
    html,
    rows: (html.match(/<tr\b/g) || []).length,
    downloads: (html.match(/exportsManager\.download\(/g) || []).length,
    deletes: (html.match(/exportsManager\.remove\(/g) || []).length,
    // The per-batch clear button appears only on shard rows (name has .partNNN).
    clearPartsBtns: (html.match(/exportsManager\.clearPartsByName\(/g) || []).length,
    size: [
        exportsManager.size(0),
        exportsManager.size(999),
        exportsManager.size(2048),
        exportsManager.size(5 * 1024 * 1024),
    ],
    quoted: [
        exportsManager._quote("it's.csv"),
        exportsManager._quote('back\\slash.csv'),
        exportsManager._quote('a"b.csv'),
    ],
};
/* The empty-state path, rendered after the populated one so the two do not
   share a fixture. */
exportsManager._groups = [];
exportsManager.render();
out.empty = sandbox.__byId('exports-mgr-body').innerHTML;
out.dlHref = '/api/exports/download?name=' + sandbox.encodeURIComponent("it's.csv");
/* A report row offers 查看 and not 下载: the file is .html and the download
   route refuses that extension, so a download button here would be a dead end. */
out.views = (html.match(/exportsManager\.view\(/g) || []).length;

/* ── the report button ─────────────────────────────────────────
   Three different outcomes of one dialog: create, create-with-AI, cancel. The
   first two must send different payloads; the third must send nothing at all. */
sandbox.canvas.nodes = {
    'node-1': { id: 'node-1', type: 'source', title: '数据源', params: {} },
    'node-2': { id: 'node-2', type: 'output', title: '', params: {} },
};

/* The report button is a small form now, not just a text + two choices. Each
   scenario drives the toggles and the row cap the dialog would hand back, so
   what is proven is the payload the button POSTs for a given set of switches: */
dialogAnswer.value = {
    value: 'ai',
    input: '  季度报告  ',
    toggles: { 'rpt-sec-charts': true, 'rpt-sec-tables': true, 'rpt-sec-facts': true, 'rpt-img-0': true },
    fields: { 'rpt-rows': '12' },
};
await exportsManager.report();
dialogAnswer.value = {
    value: 'go',
    input: '',
    toggles: { 'rpt-sec-charts': false, 'rpt-sec-tables': true, 'rpt-sec-facts': true, 'rpt-img-0': false },
    fields: { 'rpt-rows': '30' },
};
await exportsManager.report('run-7', 'stored name');
// A button that names no switch at all must still yield a full report — the
// defaults, never a silently-thinned document.
dialogAnswer.value = { value: 'go', input: 'minimal' };
await exportsManager.report();
/* ── the paper document: a different deliverable with a narrower request ─────
   The server assembles it from the LaTeX this run ALREADY filed, so the browser sends the run id
   and the title and nothing else — no toggles, no row cap, and above all no LaTeX source (a
   compiler that reads what a page pastes is a route for reading arbitrary files). Answered without
   a run, it names that and asks nothing of the server. */
const paperPosts = captured.posts.length;
dialogAnswer.value = { value: 'latex', input: '  论文标题  ' };
await exportsManager.report('run-9', 'stored name');
out.paper = captured.posts.slice(paperPosts).map((p) => ({ url: p.url, keys: Object.keys(p.body), body: p.body }));
const paperOpens = captured.opens.length;
dialogAnswer.value = { value: 'latex', input: 'x' };
await exportsManager.report();
out.paperPostsWithoutRun = captured.posts.length - paperPosts;
out.paperToastWithoutRun = captured.toasts.slice(-1)[0];
out.paperOpened = captured.opens.slice(paperOpens);
dialogAnswer.value = null;
await exportsManager.report();

out.dialogs = captured.dialogs.map((opts) => ({
    buttons: (opts.buttons || []).map((b) => [b.label, b.value, !!b.collect]),
    hasInput: !!opts.input,
    toggles: (opts.toggles || []).map((tg) => tg.id),
    fields: (opts.fields || []).map((f) => f.id),
}));
out.posts = captured.posts.slice();
out.opens = captured.opens.slice();
out.toasts = captured.toasts.slice();

/* ── deleting a file: the app's own dialog decides, and only 删除 sends ─────
   This used to be `window.confirm`, which cannot be translated, cannot be
   styled with the page, and answers with a bare boolean that hides what is
   about to be lost. It runs last and reports its own slices, so the report
   assertions above keep seeing only what the report button did. */
const triples = (opts) =>
    opts && opts.buttons ? opts.buttons.map((b) => [b.label, b.value === undefined ? null : b.value, !!b.withInput]) : null;
const postsBefore = captured.posts.length;
const toastsBefore = captured.toasts.length;
const dialogsBefore = captured.dialogs.length;

dialogAnswer.value = null;
await exportsManager.remove("it's.csv");
out.cancelledPosts = captured.posts.slice(postsBefore);
out.cancelledDialog = triples(captured.dialogs[dialogsBefore]);

dialogAnswer.value = 'go';
await exportsManager.remove('ok.csv');
out.deletedPosts = captured.posts.slice(postsBefore + out.cancelledPosts.length);
out.deletedDialog = triples(captured.dialogs[dialogsBefore + 1]);
out.deletedToasts = captured.toasts.slice(toastsBefore + out.cancelledPosts.length);

/* ── 依据名字清除该批分片: the per-shard batch clear button ─────────── */
const cnPosts0 = captured.posts.length;
const cnToasts0 = captured.toasts.length;
dialogAnswer.value = null;
await exportsManager.clearPartsByName('a.part000.csv');
out.clearNameCancelled = captured.posts.slice(cnPosts0).length;

dialogAnswer.value = 'go';
await exportsManager.clearPartsByName('a.part000.csv');
const cnNew = captured.posts.slice(cnPosts0 + out.clearNameCancelled);
out.clearNameConfirmed = {
    url: cnNew.map((p) => p.url).filter((u) => u.indexOf('/clear-name') >= 0),
    body: (cnNew.map((p) => p.body).find((b) => b && b.name === 'a.part000.csv')) || null,
    toasts: captured.toasts.slice(cnToasts0).join(' '),
};

/* ── 智能清除：按一次运行 & 按一个节点的分片 ───────────────────────────
   Two-step dialogs (pick run → confirm / pick node), so each call pops its own
   scripted answer off the queue. What matters is which endpoint gets POSTed with
   which body, that a cancel posts nothing, and that a run with no shards says so
   instead of offering a dead list. */
const scPosts0 = captured.posts.length;
const scDialogs0 = captured.dialogs.length;
dialogQueue.length = 0;
dialogQueue.push({ value: 'go', fields: { 'scr-run': 'r1' } });
dialogQueue.push('go');
await exportsManager.smartClearRun();
out.smartRunDialogs = captured.dialogs.slice(scDialogs0).map((opts) => ({
    fields: (opts.fields || []).map((f) => ({ id: f.id, type: f.type, options: (f.options || []).map((o) => o.value) })),
    buttons: (opts.buttons || []).map((b) => [b.value, !!b.collect]),
}));
out.smartRunPosts = captured.posts.slice(scPosts0);

/* Confirming the run picker but cancelling the final confirm → the run was chosen, nothing sent. */
const cancelPosts0 = captured.posts.length;
dialogQueue.length = 0;
dialogQueue.push({ value: 'go', fields: { 'scr-run': 'r1' } });
dialogQueue.push(null);
await exportsManager.smartClearRun();
out.smartRunCancelPosts = captured.posts.slice(cancelPosts0);

/* Pick run → pick node (the node dialog doubles as the confirm) → clear-run-parts. */
const spPosts0 = captured.posts.length;
const spDialogs0 = captured.dialogs.length;
dialogQueue.length = 0;
dialogQueue.push({ value: 'go', fields: { 'scp-run': 'r1' } });
dialogQueue.push({ value: 'go', fields: { 'scp-node': 'node-2' } });
await exportsManager.smartClearParts();
out.smartPartsDialogs = captured.dialogs.slice(spDialogs0).map((opts) => ({
    fields: (opts.fields || []).map((f) => ({ id: f.id, type: f.type, options: (f.options || []).map((o) => o.value) })),
}));
out.smartPartsPosts = captured.posts.slice(spPosts0);

/* A run whose batched crawl merged-and-removed its parts: named out loud, no dead node list, no POST. */
const npPosts0 = captured.posts.length;
const npToasts0 = captured.toasts.length;
dialogQueue.length = 0;
dialogQueue.push({ value: 'go', fields: { 'scp-run': 'r-merged' } });
await exportsManager.smartClearParts();
out.noPartsPosts = captured.posts.slice(npPosts0);
out.noPartsToasts = captured.toasts.slice(npToasts0);

process.stdout.write(JSON.stringify(out));
