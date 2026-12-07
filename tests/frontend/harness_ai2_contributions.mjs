/* The island's contribution tables: what a loaded panel adds, and how it is taken back.
 *
 * Bundles the REAL `shell/contributions.ts` and drives register/dispose by owner. The rules pinned
 * here are the ones a second panel would break: a duplicate name is refused, disposing one owner
 * leaves another owner's rows alone, and a partially refused module registers nothing.
 */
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
    entryPoints: [path.join(root, 'ai_ui', 'src', 'shell', 'contributions.ts')],
    bundle: true,
    write: false,
    format: 'esm',
    platform: 'neutral',
    logLevel: 'silent',
});
const moduleUrl = 'data:text/javascript;base64,' + Buffer.from(built.outputFiles[0].text).toString('base64');
const C = await import(moduleUrl);

/* 1. A command appears and the version moves. */
const before = C.contributionsVersion();
const offA = C.registerCommands([{ id: 'acme.open', title: 'Acme', run: () => {} }], 'acme');
check(C.registeredCommands().some((row) => row.id === 'acme.open'), 'the command is listed');
check(C.contributionsVersion() > before, 'the version moved so the shell re-renders');

/* 2. A duplicate is refused by name, whoever owns it. */
let refused = '';
try {
    C.registerCommands([{ id: 'acme.open', title: 'Again', run: () => {} }], 'other');
} catch (error) {
    refused = String(error.message);
}
check(refused.includes('acme.open'), 'the refusal names the duplicate: ' + refused);

/* 3. Disposing one owner removes exactly its rows. */
const offB = C.registerCommands([{ id: 'other.run', title: 'Other', run: () => {} }], 'other');
offA();
const ids = C.registeredCommands().map((row) => row.id);
check(!ids.includes('acme.open'), 'the disposed owner is gone');
check(ids.includes('other.run'), 'the other owner survives');
offB();
check(C.registeredCommands().length === 0, 'nothing is left');

/* 4. A client module registers all three kinds and one disposer takes all back. */
const dispose = C.registerClientModule('board', {
    commands: [{ id: 'board.refresh', title: 'Refresh board', run: () => {} }],
    previews: [{ kind: 'board_card', apply: async () => 'ok' }],
    toolUIs: [{ name: 'board_lookup', render: () => null }],
});
check(C.previewFor('board_card') !== undefined, 'the preview is registered');
check(C.toolUIFor('board_lookup') !== undefined, 'the tool card is registered');
check(C.registeredCommands().some((row) => row.id === 'board.refresh'), 'the command is registered');
dispose();
check(C.previewFor('board_card') === undefined, 'the preview is gone');
check(C.toolUIFor('board_lookup') === undefined, 'the tool card is gone');
check(C.registeredCommands().length === 0, 'the command is gone');

/* 5. A module whose second table is refused registers nothing from its first, and the table that
 *    refused keeps none of its own rows either: the caller never received a disposer for them. */
let partial = 0;
try {
    C.registerClientModule('broken', {
        commands: [{ id: 'broken.one', title: 'One', run: () => {} }],
        previews: [{ kind: 'broken_card', apply: async () => '' }],
        toolUIs: [
            { name: 'broken_tool', render: () => null },
            { name: 'broken_tool', render: () => null },
        ],
    });
} catch {
    partial = 1;
}
check(partial === 1, 'the duplicate tool name was refused');
check(C.registeredCommands().length === 0, 'the command from the refused module was rolled back');
check(C.previewFor('broken_card') === undefined, 'the preview from the refused module was rolled back');
check(C.toolUIFor('broken_tool') === undefined, 'the refused table kept none of its rows');

/* 6. A duplicate INSIDE one batch registers nothing, not just the rows before it. */
let sameBatch = '';
const versionBefore = C.contributionsVersion();
try {
    C.registerToolUIs(
        [
            { name: 'twice', render: () => null },
            { name: 'twice', render: () => null },
        ],
        'twice',
    );
} catch (error) {
    sameBatch = String(error.message);
}
check(sameBatch.includes('twice'), 'the in-batch duplicate is refused by name: ' + sameBatch);
check(C.toolUIFor('twice') === undefined, 'a batch refused on its last row registers none of it');
check(C.contributionsVersion() === versionBefore, 'a refused batch never moves the version');

/* 7. A row without the function its kind needs is refused by name, not stored to crash later. */
for (const [kind, register, missing, expected] of [
    ['commands', C.registerCommands, { id: 'no_run', title: 'No run' }, 'run'],
    ['previews', C.registerPreviews, { kind: 'no_apply' }, 'apply'],
    ['toolUIs', C.registerToolUIs, { name: 'no_render' }, 'render'],
]) {
    let reason = '';
    try {
        register([missing], 'broken_shape');
    } catch (error) {
        reason = String(error.message);
    }
    check(reason.includes(`no ${expected} function`), `a ${kind} row without ${expected} is refused: ` + reason);
}

/* 8. The toolkit's rows: a contribution is added as the SAME row shape a built-in has (the runtime
 *    reads `entry.render`; a bare function never draws), a product name is never replaced, and the
 *    default reads the live table (the same merge App.tsx hands to `defineToolkit`). */
const card = { render: () => null };
const merged = C.mergeToolUIs({ present_artifact: { type: 'backend', display: 'standalone', render: 'builtin' } }, [
    { name: 'board_lookup', render: card.render },
    { name: 'present_artifact', render: card.render },
]);
check(merged.board_lookup !== undefined, 'a contributed card joins the toolkit');
check(
    merged.board_lookup.type === 'backend' &&
        merged.board_lookup.display === 'standalone' &&
        typeof merged.board_lookup.render === 'function',
    'a contributed card is a toolkit row, not a bare renderer: ' + JSON.stringify(Object.keys(merged.board_lookup || {})),
);
check(merged.present_artifact.render === 'builtin', 'a built-in card wins a name clash');
const offLate = C.registerToolUIs([{ name: 'late_card', render: card.render }], 'late');
check(C.mergeToolUIs({}).late_card.render === card.render, 'the default reads the live table');
offLate();
check(C.mergeToolUIs({}).late_card === undefined, 'a disposed card leaves the toolkit');

console.log(JSON.stringify({ ok: failures.length === 0, checks, failures }, null, 2));
if (failures.length) process.exitCode = 1;
