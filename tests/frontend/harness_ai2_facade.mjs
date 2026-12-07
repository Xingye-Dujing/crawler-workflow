/* The page's door to the island: `window.CixiAiPanel` must translate each entry point into the one
   command shape the bridge handles, and the bus must apply exactly one registered handler. Both
   modules are bundled together (one copy of commands.ts) with the esbuild vite already installs. */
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

/* Node's global object has no DOM event target; the facade dispatches CustomEvents for open/close. */
const dispatched = [];
globalThis.dispatchEvent = (event) => {
    dispatched.push(event.type);
    return true;
};
if (typeof globalThis.CustomEvent !== 'function') {
    globalThis.CustomEvent = class CustomEvent {
        constructor(type, init) {
            this.type = type;
            this.detail = init ? init.detail : undefined;
        }
    };
}

const embed = path.join(root, 'ai_ui/src/embed.ts').replace(/\\/g, '/');
const commands = path.join(root, 'ai_ui/src/commands.ts').replace(/\\/g, '/');
const built = await esbuild.build({
    stdin: {
        contents: `export { installAiPanel } from '${embed}';\nexport { registerAiCommands, runAiCommand } from '${commands}';\n`,
        resolveDir: root,
        loader: 'ts',
    },
    bundle: true,
    write: false,
    format: 'esm',
    platform: 'neutral',
    logLevel: 'silent',
});
const moduleUrl = 'data:text/javascript;base64,' + Buffer.from(built.outputFiles[0].text).toString('base64');
const { installAiPanel, registerAiCommands, runAiCommand } = await import(moduleUrl);

const panel = installAiPanel();
check(globalThis.CixiAiPanel === panel, 'the page can reach the panel on window.CixiAiPanel');
for (const name of [
    'command',
    'askAbout',
    'openPanel',
    'mountArtifactGroup',
    'setProvider',
    'setModel',
    'setSkills',
    'setWidth',
]) {
    check(typeof panel[name] === 'function', 'CixiAiPanel.' + name + ' is a function');
}

const listened = [];
const off = registerAiCommands((command) => listened.push(command));
panel.askAbout({ prompt: 'p', dataset_id: 'd1' });
panel.openPanel('python');
panel.mountArtifactGroup('g1');
panel.setProvider('ollama');
panel.setModel('m1');
panel.setSkills(['s1']);
check(
    JSON.stringify(listened.map((row) => row.type)) ===
        JSON.stringify(['ask', 'panel', 'mount-group', 'provider', 'model', 'skills']),
    'every entry point maps to its own command: ' + JSON.stringify(listened),
);
check(
    listened[0].prompt === 'p' && listened[0].dataset_id === 'd1' && listened[1].id === 'python',
    'command payloads survive the door',
);

runAiCommand({ type: 'open-conversation', id: 'c1', follow: true });
check(listened[listened.length - 1].follow === true, 'the run-trace entry asks the bridge to follow');

dispatched.length = 0;
panel.command({ type: 'open-conversation', id: 'c2' });
check(
    dispatched.includes('cixi:ai-open'),
    'an open-conversation command opens the dock: a closed panel never mounted the bridge that would replay it',
);

off();
runAiCommand({ type: 'panel', id: 'skills' });
check(listened.length === 8, 'the retired handler is not called after it unregistered');
const held = [];
const off2 = registerAiCommands((command) => held.push(command));
check(
    held.length === 1 && held[0].id === 'skills',
    'a command sent before the island mounted is handed to the next registration',
);
check(listened.length === 8, 'holding a command does not replay it to a stale handler');
off2();
for (let index = 0; index < 30; index += 1) runAiCommand({ type: 'panel', id: 'p' + index });
const bounded = [];
const off3 = registerAiCommands((command) => bounded.push(command));
check(bounded.length === 20, 'the hold is bounded, not a queue that grows forever');
check(bounded[bounded.length - 1].id === 'p29', 'the newest command survives the bound');
off3();

if (failures.length) {
    console.error(JSON.stringify({ ok: false, failures }, null, 2));
    process.exit(1);
}
console.log(JSON.stringify({ ok: true, checks }));
