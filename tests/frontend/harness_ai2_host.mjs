/* Drives the REAL ai_ui/src/host.ts artifact application without a browser.

   host.ts is TypeScript, so this harness bundles it with the esbuild that vite already installs
   (resolved through ai_ui/package.json, never a second copy) and imports the result as a data
   module. It then proves the contracts the card relies on: a kind with no page writer refuses by
   name, a workflow goes through the page's own loadFromJSON/execute, a dirty canvas asks first,
   and a chart is painted by the page's viewer only after the server validated the spec. */
import { readFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import vm from 'node:vm';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const require = createRequire(path.join(root, 'ai_ui', 'package.json'));
const esbuild = require('esbuild');

const failures = [];
let checks = 0;
const check = (condition, message) => {
    checks += 1;
    if (!condition) failures.push(message);
};

globalThis.document = {
    body: { dataset: { lang: 'en' } },
    documentElement: { lang: 'en' },
};
globalThis.I18N_CATALOGUES = [];
/* The panel's real words, not a copy: app.js merges the same file in the browser. */
vm.runInThisContext(await readFile(path.join(root, 'backend/static/js/i18n/ai.js'), 'utf8'));
const catalogue = (globalThis.I18N_CATALOGUES[0] || {}).en || {};

const built = await esbuild.build({
    stdin: {
        contents:
            "export { applyArtifact, canvasDraft, lastApplySeq, undoArtifact, confirmAction } from './host.ts'\n" +
            "export { pendingConfirm, settleConfirm } from './confirm.ts'\n" +
            "export { registerPreviews } from './shell/contributions.ts'\n",
        resolveDir: path.join(root, 'ai_ui', 'src'),
        sourcefile: 'harness-entry.ts',
        loader: 'ts',
    },
    bundle: true,
    write: false,
    format: 'esm',
    platform: 'neutral',
    logLevel: 'silent',
});
const moduleUrl = 'data:text/javascript;base64,' + Buffer.from(built.outputFiles[0].text).toString('base64');
const { applyArtifact, canvasDraft, lastApplySeq, undoArtifact, confirmAction, pendingConfirm, settleConfirm, registerPreviews } =
    await import(moduleUrl);

const noCanvas = { openStudio: () => {}, implement: async () => {} };

/* 1. No page canvas: refuse by the catalogue's own sentence, never a silent no-op. */
try {
    await applyArtifact({ kind: 'workflow', payload: {}, title: 'W' }, noCanvas);
    check(false, 'a workflow without a host must throw');
} catch (error) {
    check(error.message === catalogue['ai.artifactNeedsCanvas'], 'refusal names the missing canvas: ' + error.message);
}

/* 2. The page's loader is the writer: payload + detachFile, layout reset, optional run. */
let loaded = null;
let loads = 0;
let reset = 0;
let ran = 0;
globalThis.workflow = {
    loadFromJSON(payload, options) {
        loads += 1;
        loaded = { payload, options };
        return true;
    },
    async execute() {
        ran += 1;
    },
};
globalThis.LayoutStrategy = { reset: () => (reset += 1) };
const applied = await applyArtifact({ kind: 'workflow_draft', payload: { nodes: [] }, title: 'W' }, noCanvas, {
    run: true,
});
check(loaded && Array.isArray(loaded.payload.nodes), 'loadFromJSON got the artifact payload');
check(loaded.options.detachFile === true, 'the loaded canvas detaches the open file');
check(reset === 1, 'the layout strategy is reset after loading');
check(ran === 1, 'run:true executes the loaded workflow');
check(applied === (catalogue['ai.workflowApplied'] || '').replace('{name}', 'W'), 'apply reports the load: ' + applied);

/* 3. The classic page's getter bridge wins: canvas/workflow are lexical consts, not window props. */
let bridged = 0;
globalThis.__cixiHost = {
    workflow: {
        loadFromJSON() {
            bridged += 1;
            return true;
        },
    },
    canvas: { dirty: false },
};
await applyArtifact({ kind: 'workflow', payload: { nodes: [] }, title: 'B' }, noCanvas);
check(bridged === 1 && loads === 1, 'the page bridge is the writer, not a bare global');
delete globalThis.__cixiHost;

/* 4. A dirty canvas asks first; a declined dialog writes nothing. */
let asked = 0;
globalThis.canvas = { dirty: true };
const declined = await applyArtifact({ kind: 'workflow', payload: { nodes: [] }, title: 'W2' }, {
    ...noCanvas,
    confirm: async () => {
        asked += 1;
        return false;
    },
});
check(asked === 1, 'a dirty canvas asks before replacing');
check(declined === '' && loads === 1, 'a declined confirmation writes nothing');

/* 4b. The confirmation repeats the server's own preview sentence; the card never diffs the canvas. */
let previewMessage = '';
globalThis.canvas = { dirty: false };
await applyArtifact(
    { kind: 'workflow', payload: { nodes: [] }, title: 'P' },
    {
        ...noCanvas,
        confirm: async (options) => {
            previewMessage = options.message;
            return true;
        },
    },
    { preview: 'server preview: 0 add, 0 change, 1 remove' },
);
check(
    previewMessage === 'server preview: 0 add, 0 change, 1 remove',
    'the review is the server sentence passed in: ' + previewMessage,
);
delete globalThis.canvas;

/* 4c. A clean canvas with no preview has nothing to describe, so nothing is asked. */
let unasked = 0;
globalThis.canvas = { dirty: false, serializeDraft: () => ({ nodes: [], connections: [] }) };
await applyArtifact({ kind: 'workflow', payload: { nodes: [] }, title: 'Q' }, {
    ...noCanvas,
    confirm: async () => {
        unasked += 1;
        return false;
    },
});
check(unasked === 0, 'a clean canvas with no preview sentence loads without a dialog');
check(
    canvasDraft()?.nodes?.length === 0,
    'the preview request reads the page canvas draft, never a copy of it',
);
delete globalThis.canvas;
check(canvasDraft() === null, 'no page canvas means no draft to send');

/* 4c. One apply earns one undo, and only while it is still the last apply: the card that applied an
   older workflow cannot take back the newer one the reader just accepted. */
let undone = 0;
let depth = 4;
globalThis.canvas = {
    undo: () => {
        undone += 1;
        depth = Math.max(0, depth - 1);
    },
    historyDepth: () => depth,
};
/* The page's loadFromJSON records its own history step while it runs, exactly like the real
   canvas.saveState; the depth the apply ends at is therefore 5, not the pre-apply 4. */
globalThis.workflow = {
    loadFromJSON() {
        depth += 1;
        return true;
    },
};
await applyArtifact({ kind: 'workflow', payload: { nodes: [] }, title: 'U' }, noCanvas);
const token = lastApplySeq();
check(token > 0, 'a successful apply hands its card a token');
let refused = false;
try {
    undoArtifact(token - 1);
} catch {
    refused = true;
}
check(refused && undone === 0, 'a card that is not the last apply cannot undo it');

/* A reader edit after the apply changes the depth. Undo must refuse by name instead of peeling
   that edit off to reach the apply's start. */
depth += 1;
let afterEdit = '';
try {
    undoArtifact(token);
} catch (error) {
    afterEdit = error.message;
}
check(afterEdit === (catalogue['ai.undoAfterEdits'] || ''), 'a later edit refuses the apply undo: ' + afterEdit);
check(undone === 0, 'the refused undo touched nothing');
depth -= 1;
check(undoArtifact(token) === (catalogue['ai.workflowUndone'] || ''), 'undo reports the catalogue sentence');
check(undone === 1 && depth === 4, 'undo walks the canvas back to the depth the apply started at');
check(lastApplySeq() === 0, 'the token is spent once it undoes');
delete globalThis.canvas;

/* 5. A chart is validated by the server, rendered by the page's own painter. */
const calls = [];
globalThis.fetch = async (url) => {
    calls.push(String(url));
    if (String(url).endsWith('/chart/preview')) {
        return { ok: true, json: async () => ({ ok: true, request: { dataset_id: 'd1' } }) };
    }
    return { ok: true, json: async () => ({ ok: true, chart_results: {} }) };
};
try {
    await applyArtifact({ kind: 'chart_spec', payload: { chart_type: 'bar', dataset_id: 'd1' } }, noCanvas);
    check(false, 'a chart without a painter must throw');
} catch (error) {
    check(error.message === catalogue['ai.chartPainterMissing'], 'refusal names the missing painter: ' + error.message);
}
check(calls[0] && calls[0].includes('/api/ai/ws/chart/preview'), 'the spec is validated first');
check(calls[1] && calls[1].includes('/api/visualize/render'), 'the validated request is rendered second');
let painted = null;
globalThis.renderChartPreview = (result) => (painted = result);
const rendered = await applyArtifact({ kind: 'chart_spec', payload: { chart_type: 'bar', dataset_id: 'd1' } }, noCanvas);
check(painted && painted.ok === true, 'the page painter receives the render result');
check(rendered === catalogue['ai.chartRendered'], 'the card reports the render');

/* 6. An editor artifact opens the panel with the payload; an unknown kind asks the assistant. */
const opened = [];
let implemented = '';
const host = {
    openPanel: (id, params) => opened.push({ id, params }),
    implement: async (text) => (implemented = text),
};
await applyArtifact({ kind: 'skill_draft', payload: { id: 'probe', prompt: 'p' } }, host);
check(opened[0] && opened[0].id === 'skills' && opened[0].params.skill.id === 'probe', 'skill_draft opens the editor');
await applyArtifact({ kind: 'plugin_manifest', payload: { id: 'p', version: '1.0.0' } }, host);
check(
    opened[1] && opened[1].id === 'plugins' && opened[1].params.manifest.includes('"version"'),
    'plugin opens the installer',
);
await applyArtifact({ kind: 'report', payload: {}, title: 'R' }, host);
check(implemented.includes('R'), 'an unwritable kind asks the assistant to build it');

/* 7. A loaded panel's preview renders its own kind, and a product kind still wins a name clash. */
let contributed = 0;
const unregister = registerPreviews(
    [{ kind: 'board_card', apply: async () => ((contributed += 1), 'contributed') }],
    'board',
);
const contributedAnswer = await applyArtifact({ kind: 'board_card', payload: {} }, host);
check(contributedAnswer === 'contributed' && contributed === 1, 'a contributed preview renders its kind');
unregister();
let askedAfter = '';
await applyArtifact({ kind: 'board_card', payload: {} }, { ...host, implement: async (text) => (askedAfter = text) });
check(askedAfter !== '' && contributed === 1, 'with the panel gone the kind asks the assistant again');

let shadowed = 0;
const unregisterShadow = registerPreviews(
    [{ kind: 'plugin_manifest', apply: async () => ((shadowed += 1), 'x') }],
    'board',
);
opened.length = 0;
await applyArtifact({ kind: 'plugin_manifest', payload: { id: 'p', version: '1.0.0' } }, host);
check(
    shadowed === 0 && opened.length === 1 && opened[0].id === 'plugins',
    'a contributed preview cannot shadow a product kind',
);
unregisterShadow();

/* 10. A host with no dialog shell (the /ai2 preview) answers its own confirmation. */
const islandAnswer = confirmAction('delete this?');
const request = pendingConfirm();
check(request?.message === 'delete this?', 'the island dialog carries the question');
settleConfirm(true);
check((await islandAnswer) === true, 'the island confirmation resolves what the reader chose');
const refusedAnswer = confirmAction('dismiss me');
settleConfirm(false);
check((await refusedAnswer) === false, 'dismissing the island dialog is a no');
check(pendingConfirm() === null, 'a settled request is no longer pending');

/* 11. When the page lends showDialog, that shell is the one that answers. */
let hostAsked = 0;
globalThis.__cixiHost = {
    showDialog: async (options) => {
        hostAsked += 1;
        return options.message === 'host';
    },
};
check((await confirmAction('host')) === true && hostAsked === 1, 'the page dialog answers when lent');
delete globalThis.__cixiHost;

if (failures.length) {
    console.error(JSON.stringify({ ok: false, failures }, null, 2));
    process.exit(1);
}
console.log(JSON.stringify({ ok: true, checks }));
