/* Drives the REAL ai_ui/src/activity.ts without a browser.

   The panel must always be able to say what the assistant is doing: a running tool names its own
   job, a tool call the model is still writing is named from its draft, streaming text is writing
   the answer, and an idle running turn is thinking. These cases pin the mapping and the waiting
   states, including the artifact kind that makes a workflow draft say so. */
import { createRequire } from 'node:module';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const require = createRequire(path.join(root, 'ai_ui', 'package.json'));
const esbuild = require('esbuild');

const failures = [];
let checks = 0;
const check = (condition, message) => {
    checks += 1;
    if (!condition) failures.push(message);
};

/* i18n.ts reads the document only when t() is called; the harness asks for one label. */
globalThis.document = { body: { dataset: { lang: 'zh' } }, documentElement: { lang: 'zh' } };
globalThis.I18N_CATALOGUES = [
    { en: { 'ai.activity.workflowDraft': 'Generating the workflow draft…' }, zh: { 'ai.activity.workflowDraft': '正在生成工作流草稿…' } },
];

const built = await esbuild.build({
    entryPoints: [path.join(root, 'ai_ui/src/activity.ts')],
    bundle: true,
    write: false,
    format: 'esm',
    platform: 'neutral',
    logLevel: 'silent',
});
const moduleUrl = 'data:text/javascript;base64,' + Buffer.from(built.outputFiles[0].text).toString('base64');
const { activityForItem, activeActivity, activityLabel, artifactActivity, toolActivity } = await import(moduleUrl);

const assistant = (blocks, extra = {}) => ({
    kind: 'assistant',
    id: 'a1',
    turnId: 't1',
    messageId: '',
    blocks,
    status: 'running',
    startedAt: 0,
    ...extra,
});
const tool = (name, extra = {}) => ({
    type: 'tool',
    id: 'c1',
    name,
    input: {},
    status: 'running',
    startedAt: 0,
    ...extra,
});

/* 1. An empty running turn is thinking; streaming text is writing. */
check(activityForItem(assistant([]))?.key === 'ai.activity.thinking', 'an empty turn is thinking');
check(
    activityForItem(assistant([{ type: 'text', text: '好的' }]))?.key === 'ai.activity.writing',
    'streaming text is writing the answer',
);

/* 2. A running tool names its own job, and the specific ones win over the generic fallback. */
check(
    activityForItem(assistant([tool('ask_user_question')]))?.key === 'ai.activity.questionCard',
    'a question tool says it is generating the question card',
);
check(
    activityForItem(assistant([tool('present_artifact', { input: { kind: 'workflow_draft' } })]))?.key ===
        'ai.activity.workflowDraft',
    'a workflow draft artifact says so',
);
check(activityForItem(assistant([tool('dataset_peek')]))?.key === 'ai.activity.dataset', 'dataset tools read a dataset');
check(
    activityForItem(assistant([tool('mystery_tool')]))?.params?.tool === 'mystery_tool',
    'an unknown tool still names itself',
);

/* 3. A tool call still being written is named from its draft, before any block exists. */
check(
    activityForItem(assistant([], { draft: { tool: 'present_artifact', kind: 'workflow_draft' } }))?.key ===
        'ai.activity.workflowDraft',
    'a draft workflow artifact is named while it is written',
);
check(
    activityForItem(assistant([], { draft: { tool: 'ask_user_question' } }))?.key === 'ai.activity.questionCard',
    'a draft question card is named while it is written',
);

/* 4. Progress rides along without inventing a percentage. */
const progress = toolActivity('browser_collect', {}, { stage: 'page', note: '3/10', done: 3, total: 10 });
check(progress.note === 'page · 3/10', 'stage and note are one line');
check(progress.done === 3 && progress.total === 10, 'a real total is carried');
check(toolActivity('browser_collect', {}, { stage: 'stdout' }).note === undefined, 'stdout is not a stage');

/* 5. Waiting states come from the pending card, not from a guess. */
check(
    activityForItem(
        assistant([tool('ask_user_question', { pending: true, questions: [{ id: 'q1', question: '选哪个？' }] })]),
    )?.key === 'ai.activity.waitingAnswer',
    'a pending question waits for an answer',
);
check(
    activityForItem(
        assistant([
            tool('request_approval', {
                pending: true,
                questions: [{ id: 'approval', question: '允许吗？', options: [{ label: '允许', value: 'approve' }] }],
            }),
        ]),
    )?.key === 'ai.activity.waitingApproval',
    'a pending approval waits for approval',
);

/* 6. A settled turn has no line; a finished tool means the model is reading its result. */
check(activityForItem(assistant([], { status: 'done' })) === null, 'a done turn has no activity');
check(
    activityForItem(assistant([tool('dataset_peek', { status: 'done' })]))?.key === 'ai.activity.thinking',
    'after a tool result the model is thinking again',
);
check(activityForItem(assistant([], { status: 'paused', stopped: true })) === null, 'a stopped turn has no activity');

/* 7. The line always describes the newest live turn. */
const older = assistant([], { id: 'a0', status: 'done' });
const live = assistant([tool('browser_open')], { id: 'a2' });
check(activeActivity([older, live])?.key === 'ai.activity.browser', 'the newest live turn wins');
check(activeActivity([older]) === null, 'a finished transcript has no activity');

/* 8. The key reaches the catalogue, and an unknown kind still has a word. */
check(activityLabel({ key: 'ai.activity.workflowDraft' }) === '正在生成工作流草稿…', 'the label is the catalogue line');
check(artifactActivity('report').key === 'ai.activity.report', 'a report names itself');
check(artifactActivity('unknown_kind').key === 'ai.activity.artifact', 'an unknown artifact kind falls back');

if (failures.length) {
    console.error(JSON.stringify({ ok: false, failures }, null, 2));
    process.exit(1);
}
console.log(JSON.stringify({ ok: true, checks }));
