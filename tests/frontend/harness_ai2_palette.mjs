/* The command palette as the reader sees it: a contributed command becomes a row.
 *
 * The React component is the real `CommandPalette.tsx`, server-rendered with the real contribution
 * table. That proves the two rules a source grep cannot: a loaded panel's command reaches the list,
 * and an id the shell already owns keeps the shell's own label (a contribution never replaces it).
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

/* `i18n.ts` reads the page's language; nothing else needs a DOM for a server render. */
globalThis.document = { body: { dataset: { lang: 'en' } }, documentElement: { lang: 'en' } };

const built = await esbuild.build({
    stdin: {
        contents: [
            "export { createElement } from 'react'",
            "export { renderToStaticMarkup } from 'react-dom/server.browser'",
            "export { CommandPalette } from './CommandPalette'",
            "export { SessionContext } from './session-context'",
            "export { registerCommands } from './shell/contributions'",
        ].join('\n'),
        resolveDir: path.join(root, 'ai_ui', 'src'),
        sourcefile: 'harness-palette-entry.ts',
        loader: 'ts',
    },
    bundle: true,
    write: false,
    format: 'esm',
    platform: 'neutral',
    jsx: 'automatic',
    logLevel: 'silent',
});
const moduleUrl = 'data:text/javascript;base64,' + Buffer.from(built.outputFiles[0].text).toString('base64');
const { createElement, renderToStaticMarkup, CommandPalette, SessionContext, registerCommands } =
    await import(moduleUrl);

const session = {
    conversations: [{ id: 'c1', title: 'Earlier talk' }],
    newChat() {},
    send() {},
    openConversation() {},
};
const props = {
    open: true,
    onClose() {},
    onNew() {},
    onChat() {},
    onSessions() {},
    onSettings() {},
    onMonitors() {},
    onStudio() {},
};

function paint() {
    return renderToStaticMarkup(
        createElement(
            SessionContext.Provider,
            { value: session },
            createElement(CommandPalette, props),
        ),
    );
}

/* 1. A contributed command is drawn, beside the shell's own actions and conversations. */
const off = registerCommands([{ id: 'acme.open', title: 'Open the Acme board', run() {} }], 'acme');
const withContribution = paint();
check(withContribution.includes('Open the Acme board'), 'a contributed command reaches the palette');
check(withContribution.includes('Earlier talk'), 'the shell rows are still there');
check(withContribution.includes('ai.newChat'), "the shell's own new-chat action is still the first row");

/* 2. Disposing the owner takes the command back out of the list. */
off();
const withoutContribution = paint();
check(!withoutContribution.includes('Open the Acme board'), 'a disposed command is gone');

/* 3. A contributed id the shell already owns keeps the shell's label. */
const hijack = registerCommands([{ id: 'new', title: 'HIJACKED new chat', run() {} }], 'acme');
const guarded = paint();
check(!guarded.includes('HIJACKED new chat'), 'a contribution cannot replace a built-in command');
check(guarded.includes('ai.newChat'), 'the built-in label survives');
hijack();

/* React's server renderer keeps a scheduling handle open in Node; the scenario is complete, so the
 * process ends here (after the report flushed) instead of waiting on a timer nobody owns. */
process.stdout.write(JSON.stringify({ ok: failures.length === 0, checks, failures }, null, 2) + '\n', () =>
    process.exit(failures.length ? 1 : 0),
);
