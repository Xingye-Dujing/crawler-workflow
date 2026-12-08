/* Drives the REAL ai_ui/src/session-groups.ts without a browser.

   The session sidebar groups by working folder: a chosen folder (or an artifact group)
   is a group, the conversation's own sandbox directory is not, ungrouped chats stay last,
   and a search expands every match without losing the reader's collapse state. */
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
    entryPoints: [path.join(root, 'ai_ui/src/session-groups.ts')],
    bundle: true,
    write: false,
    format: 'esm',
    platform: 'neutral',
    logLevel: 'silent',
});
const moduleUrl = 'data:text/javascript;base64,' + Buffer.from(built.outputFiles[0].text).toString('base64');
const { groupSessions, sessionGroup, UNGROUPED_KEY } = await import(moduleUrl);

const row = (id, title, extra = {}) => ({ id, title, ...extra });
const folder = (id, title, label, at = 0) => row(id, title, { workspaceKind: 'folder', workspaceLabel: label, lastMessageAt: at });
const auto = (id, title, at = 0) => row(id, title, { workspaceKind: 'auto', workspaceLabel: id, lastMessageAt: at });
const labels = (result) => result.groups.map((group) => group.label);

/* 1. Nothing to group yet. */
const empty = groupSessions([]);
check(empty.groups.length === 0 && empty.flat === false, 'an empty list has no groups');

/* 2. The conversation's own sandbox is one ungrouped bucket, and a single group draws flat. */
const own = groupSessions([auto('conv_1', 'one'), auto('conv_2', 'two')]);
check(own.groups.length === 1 && own.groups[0].key === UNGROUPED_KEY, 'own sandboxes share one bucket');
check(own.flat === true, 'a single expanded group is the flat list');

/* 3. Real folders sort by newest activity; the catch-all stays last. */
const mixed = groupSessions(
    [
        folder('a', 'old paper', 'papers', 100),
        auto('b', 'scratch', 300),
        folder('c', 'data prep', 'data', 200),
        folder('d', 'new paper', 'papers', 400),
    ],
    { ungroupedLabel: '未分组' },
);
check(labels(mixed).join('|') === 'papers|data|未分组', 'folders sort by newest activity and the catch-all is last');
check(mixed.groups[mixed.groups.length - 1].kind === 'ungrouped', 'the catch-all is last even when it is newer');
check(mixed.groups[0].indices.join(',') === '0,3', 'a group keeps the rows input order');

/* 4. An artifact group is its own kind; a legacy label without a kind still groups. */
check(sessionGroup(row('g', 'x', { workspaceKind: 'group', workspaceLabel: '报告' }), '未分组').kind === 'group', 'artifact groups are named as such');
check(sessionGroup(row('l', 'x', { workspaceLabel: 'legacy' }), '未分组').kind === 'folder', 'a label without a kind still groups');
check(sessionGroup(row('e', 'x'), '未分组').key === UNGROUPED_KEY, 'no label means ungrouped');

/* 5. Search: a folder-name hit shows the whole folder, a title hit filters rows. */
const byFolder = groupSessions(
    [folder('a', 'alpha', 'papers', 100), folder('b', 'beta', 'papers', 90), folder('c', 'gamma', 'data', 80)],
    { query: '  PAPER ' },
);
check(byFolder.searching === true, 'a query is a search');
check(byFolder.groups.length === 1 && byFolder.groups[0].indices.join(',') === '0,1', 'a folder hit keeps every row in it');

const byTitle = groupSessions(
    [folder('a', 'alpha', 'papers', 100), folder('b', 'beta', 'papers', 90), folder('c', 'gamma', 'data', 80)],
    { query: 'beta' },
);
check(byTitle.groups.length === 1 && byTitle.groups[0].indices.join(',') === '1', 'a title hit keeps only matching rows');
check(groupSessions([folder('a', 'alpha', 'papers')], { query: 'nope' }).groups.length === 0, 'no match is no group');

/* 6. The translated catch-all name is searchable too. */
check(
    groupSessions([auto('conv_1', 'one')], { query: '未分组', ungroupedLabel: '未分组' }).groups.length === 1,
    'the catch-all label can be searched',
);

/* 7. Collapse hides rows but a search ignores it; one collapsed group needs its header. */
const collapsed = groupSessions(
    [folder('a', 'alpha', 'papers', 100), folder('b', 'beta', 'papers', 90), folder('c', 'gamma', 'data', 80)],
    { collapsed: new Set(['folder:papers']) },
);
check(collapsed.groups.find((group) => group.key === 'folder:papers')?.expanded === false, 'a collapsed group is closed');
check(
    groupSessions([folder('a', 'alpha', 'papers')], { collapsed: new Set(['folder:papers']) }).flat === false,
    'the only group collapsed still draws its header',
);
check(
    groupSessions([folder('a', 'alpha', 'papers')], { query: 'a', collapsed: new Set(['folder:papers']) }).groups[0].expanded === true,
    'searching expands a collapsed group',
);
check(
    groupSessions([folder('a', 'alpha', 'papers')], { query: 'a' }).flat === false,
    'a search keeps its folder header',
);

if (failures.length) {
    console.error(JSON.stringify({ ok: false, failures }, null, 2));
    process.exit(1);
}
console.log(JSON.stringify({ ok: true, checks }));
