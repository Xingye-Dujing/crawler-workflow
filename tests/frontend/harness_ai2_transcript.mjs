/* Drives the REAL ai_ui/src/model.ts transcript folding without a browser.

   One question card is ONE tool block. The engine streams the model's tool_start and then names
   the pending call it paused on; both used to be written as a block, so the panel showed two
   cards, and the answer (which arrives under the model's tool-call id) never landed on the second
   one — a reload asked the same question again. Transcripts written before that fix still hold
   both blocks, so folding also heals them on read. */
import { readFile } from 'node:fs/promises';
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

const built = await esbuild.build({
    entryPoints: [path.join(root, 'ai_ui/src/model.ts')],
    bundle: true,
    write: false,
    format: 'esm',
    platform: 'neutral',
    logLevel: 'silent',
});
const moduleUrl = 'data:text/javascript;base64,' + Buffer.from(built.outputFiles[0].text).toString('base64');
const { fromStored, assistantItem, applyEvent, approvalDecision } = await import(moduleUrl);

/* 1. A live turn: tool_start then the question event is one block that remembers both ids. */
const live = assistantItem('a-live');
applyEvent(live, {
    type: 'tool_start',
    id: 'call-2',
    name: 'ask_user_question',
    arguments: { question: '用哪个数据集？', options: ['ds1'] },
});
applyEvent(live, {
    type: 'question',
    call_id: 'ask_10',
    tool_call_id: 'call-2',
    questions: [{ id: 'ask_10', question: '用哪个数据集？', options: ['ds1'] }],
});
const liveTools = live.blocks.filter((block) => block.type === 'tool');
check(liveTools.length === 1, 'a question is ONE block, not one per id');
check(liveTools[0].id === 'call-2', 'the block keeps the id its tool_result will carry');
check(liveTools[0].pendingId === 'ask_10', 'the block remembers the pending call the answer names');
check(Array.isArray(liveTools[0].questions) && liveTools[0].questions.length === 1, 'the card has its questions');

/* The answer arrives under the model's tool-call id and lands on that same block. */
applyEvent(live, { type: 'tool_result', id: 'call-2', ok: true, result: '[{"id":"ask_10","selected":["ds1"]}]' });
check(liveTools[0].result !== undefined, 'the answer lands on the block that asked');
check(liveTools[0].pending === false, 'the result clears the pending flag; another tab cannot re-answer it');

/* An external agent names the call id in tool_progress, the harness names the tool. Both must find
   the running card. */
applyEvent(live, { type: 'tool_start', id: 'call-9', name: 'read_file', arguments: {} });
applyEvent(live, { type: 'tool_progress', tool: 'call-9', stage: 'reading the file', done: 1, total: 2 });
const progressBlock = live.blocks.find((block) => block.type === 'tool' && block.id === 'call-9');
check(progressBlock?.progress?.stage === 'reading the file', 'a call-id progress event reaches its card');

/* An ACP plan has no update_plan tool block; the panel still draws the plan card, live and after
   a reload. */
const acp = assistantItem('a-acp');
applyEvent(acp, { type: 'plan', steps: ['read', 'answer'] });
const livePlan = acp.blocks.find((block) => block.type === 'tool' && block.name === 'update_plan');
check(livePlan?.result?.steps?.length === 2, 'an ACP plan becomes the plan card the panel renders');
const storedPlan = fromStored([
    { id: 'p1', role: 'assistant', turn_id: 't-plan', blocks: [{ type: 'plan', steps: ['read', 'answer'] }] },
]);
const storedPlanBlock = storedPlan
    .flatMap((item) => (item.kind === 'assistant' ? item.blocks : []))
    .find((block) => block.type === 'tool' && block.name === 'update_plan');
check(storedPlanBlock?.result?.steps?.length === 2, 'a stored ACP plan survives a reload as a card');

/* 2. A stored turn written by the fixed engine: the question block and its answer are separate
   assistant rows of the same turn. */
const fixed = fromStored([
    { id: 'u1', role: 'user', blocks: [{ type: 'text', text: '用哪个数据集？' }] },
    {
        id: 'a1',
        role: 'assistant',
        turn_id: 't1',
        blocks: [
            {
                type: 'tool_use',
                id: 'call-3',
                name: 'ask_user_question',
                input: { questions: [{ id: 'ask_11', question: '用哪个数据集？', options: ['ds1'] }] },
                pending_id: 'ask_11',
            },
        ],
    },
    {
        id: 'a2',
        role: 'assistant',
        turn_id: 't1',
        blocks: [{ type: 'tool_result', tool_use_id: 'call-3', content: '[{"id":"ask_11","selected":["ds1"]}]' }],
    },
]);
const fixedTools = fixed.flatMap((item) => (item.kind === 'assistant' ? item.blocks : [])).filter((b) => b.type === 'tool');
check(fixedTools.length === 1, 'a stored question is ONE block');
check(fixedTools[0].pendingId === 'ask_11', 'a stored card still knows the call its answer names');
check(fixedTools[0].result !== undefined, 'a stored answer attaches across the turn’s rows');

/* 3. A turn written before the fix: the model's call and the synthesized card are two blocks.
   Reading it folds them into one, so an old chat stops showing two cards. */
const legacy = fromStored([
    { id: 'u2', role: 'user', blocks: [{ type: 'text', text: '用哪个数据集？' }] },
    {
        id: 'b1',
        role: 'assistant',
        turn_id: 't2',
        blocks: [
            {
                type: 'tool_use',
                id: 'call-4',
                name: 'ask_user_question',
                input: { question: '用哪个数据集？', options: ['ds1'] },
            },
            {
                type: 'tool_use',
                id: 'ask_12',
                name: 'ask_user_question',
                input: { questions: [{ id: 'ask_12', question: '用哪个数据集？', options: ['ds1'] }] },
            },
        ],
    },
    {
        id: 'b2',
        role: 'assistant',
        turn_id: 't2',
        blocks: [{ type: 'tool_result', tool_use_id: 'call-4', content: '[{"id":"ask_12","selected":["ds1"]}]' }],
    },
]);
const legacyTools = legacy
    .flatMap((item) => (item.kind === 'assistant' ? item.blocks : []))
    .filter((b) => b.type === 'tool');
check(legacyTools.length === 1, 'an old duplicated card folds into one block');
check(legacyTools[0].id === 'call-4', 'the folded card keeps the id the answer arrived under');
check(legacyTools[0].pendingId === 'ask_12', 'the folded card carries the pending call');
check(legacyTools[0].result !== undefined, 'the answer read from an old transcript still shows');

/* 4. A turn's user row writes each attachment as its own block, not in meta: the bubble must
   still name what was sent after a reload. */
const withFile = fromStored([
    {
        id: 'u3',
        role: 'user',
        blocks: [
            { type: 'text', text: '看看这份文件' },
            { name: 'README.md', text: '# 采析绘', image: '', file_id: 'file_1' },
        ],
    },
]);
check(withFile[0].kind === 'user', 'the user row is one item');
check(withFile[0].files.length === 1, 'the file the model received is one attachment');
check(withFile[0].files[0] === 'README.md', 'the bubble names the sent file');

/* 5. A stored failure block is the turn's ERROR, not a paragraph: as text it lost the error card
   the live event had drawn. */
const { toThreadMessage } = await import(moduleUrl);
const failed = fromStored([
    {
        id: 'e1',
        role: 'assistant',
        turn_id: 't3',
        status: 'done',
        blocks: [{ type: 'error', text: 'The provider rate-limited the request (429)' }],
    },
]);
check(failed[0].kind === 'assistant' && failed[0].status === 'error', 'a stored failure reads as an error turn');
check(failed[0].kind === 'assistant' && failed[0].error.includes('429'), 'the failure keeps its sentence');
const failedMessage = toThreadMessage(failed[0]);
const failedStatus = failedMessage.status;
check(
    failedStatus && failedStatus.type === 'incomplete' && failedStatus.reason === 'error',
    'the runtime draws its error card for a reloaded failure',
);

/* 6. A reattached turn replays the panel's wire names: the persisted artifact lands on the one
   tool block it belongs to, so the structured card is drawn while the turn is still running. */
const reattached = assistantItem('a-reattach');
applyEvent(reattached, {
    type: 'tool_start',
    id: 'call-art',
    name: 'present_artifact',
    arguments: { kind: 'ui_block', payload: { block: { type: 'Card', title: '卡片' } } },
});
applyEvent(reattached, {
    type: 'artifact',
    artifact: { id: 'art_1', kind: 'ui_block', payload: { block: { type: 'Card', title: '卡片' } } },
});
const artTools = reattached.blocks.filter(
    (block) => block.type === 'tool' && block.name === 'present_artifact',
);
check(artTools.length === 1, 'a reattached artifact is ONE tool block');
check(artTools[0].result?.artifact?.kind === 'ui_block', 'the reattached block carries its artifact');

/* 7. A tool call the model is still writing is a DRAFT, not a block: it names the work, and the
   tool_start that follows replaces it so nothing is drawn twice. */
const drafting = assistantItem('a-draft');
applyEvent(drafting, { type: 'tool_draft', tool: 'present_artifact', kind: 'workflow_draft' });
check(drafting.draft?.tool === 'present_artifact', 'a draft names the tool being written');
check(drafting.draft?.kind === 'workflow_draft', 'the draft carries the readable artifact kind');
check(drafting.blocks.length === 0, 'a draft is not a tool block');
applyEvent(drafting, {
    type: 'tool_start',
    id: 'call-draft',
    name: 'present_artifact',
    arguments: { kind: 'workflow_draft', payload: {} },
});
check(drafting.draft === undefined, 'the started tool clears its draft');
check(drafting.blocks.length === 1, 'the started tool is the one block');

/* 8. An answered approval keeps its decision: the live payload and the stored tool result are the
   only facts left once the card's `approval` is gone, and a denial must not render as finished. */
check(approvalDecision({ approved: false }) === false, 'a live denial is a denial');
check(approvalDecision('{"approved": false}') === false, 'a stored denial string is a denial');
check(approvalDecision({ approved: true }) === true, 'a live approval is an approval');
check(approvalDecision(undefined) === undefined, 'an unanswered card has no decision');
check(approvalDecision('not json') === undefined, 'a malformed result is not guessed');

if (failures.length) {
    console.error(JSON.stringify({ ok: false, failures }, null, 2));
    process.exit(1);
}
console.log(JSON.stringify({ ok: true, checks }));
