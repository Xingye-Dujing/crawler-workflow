/* The classic host: one boot map, one renderer table, one dock slot.
 *
 * Two panels are driven here: one with a page half (its toggle is called) and one data panel
 * (no page code: the host builds the DOM and calls the declared operation through the action
 * door). Closing either must clear the inline height the resize handle writes.
 */
import { readFileSync } from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { fileURLToPath } from 'node:url';

import { baseSandbox, fixWindow } from './harness_dom.mjs';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const calls = [];
const answers = {
    '/api/panels': {
        api: 1,
        entries: [
            {
                id: 'console',
                enabled: true,
                placements: [{ host: 'classic', region: 'dock', renderer: 'console' }],
            },
            {
                id: 'acme_notes',
                title: 'Acme notes',
                enabled: true,
                placements: [{ host: 'classic', region: 'dock', renderer: 'schema' }],
                schema: { view: 'list', operation: 'acme.notes', columns: ['title', 'count'] },
                resources: ['acme.notes'],
            },
        ],
    },
    '/api/panels/acme_notes/call': {
        ok: true,
        result: { rows: [{ title: '第一条', count: 2 }, { title: '第二条', count: 5 }] },
    },
};

const sandbox = {
    ...baseSandbox(),
    console: { log() {}, warn() {}, error() {} },
    fetch: (url) => {
        calls.push(String(url));
        const key = String(url).startsWith('/api/panels?') ? '/api/panels' : String(url);
        const payload = answers[key];
        return Promise.resolve({
            ok: Boolean(payload),
            status: payload ? 200 : 404,
            json: () => Promise.resolve(payload || { ok: false, error: 'not found' }),
        });
    },
    toggleConsole: () => calls.push('toggleConsole'),
};
vm.createContext(sandbox);
fixWindow(vm, sandbox);
/* This harness WANTS the boot map, so the page looks like a real http page (the host skips the
   fetch in a harness whose location has no protocol, to keep the scenario's fetch answers). */
sandbox.location.protocol = 'http:';
sandbox.location.href = 'http://localhost:5000/';
vm.runInContext(readFileSync(path.join(root, 'backend', 'static', 'js', 'panel-host.js'), 'utf8'), sandbox);

const out = {};
await sandbox.PanelHost.ready();

/* 1. A page-backed panel still goes through its own toggle. */
sandbox.PanelHost.open('console');
out.pageBacked = calls.includes('toggleConsole');

/* 2. A data panel builds its DOM and renders the operation's rows. */
const opened = sandbox.PanelHost.open('acme_notes');
const element = sandbox.__byId('acme_notes-panel');
out.genericOpened = opened === true && !!element && element.classList.contains('open');
await new Promise((resolve) => setImmediate(resolve));
const body = sandbox.__byId('acme_notes-body');
out.genericBody = body ? String(body.textContent) : '';
out.genericRows = body ? body.querySelectorAll('tr').length : 0;
out.operationCalled = calls.includes('/api/panels/acme_notes/call');

/* 3. Opening another dock closes this one and clears its height. */
const other = sandbox.__byId('console-panel');
other.classList.add('open');
other.style.height = '300px';
sandbox.PanelHost.closeDock('');
out.closedHeight = other.style.height;
out.closed = !other.classList.contains('open');

/* 4. A second press on the generic panel closes it. */
element.classList.add('open');
sandbox.PanelHost.open('acme_notes');
out.toggledOff = !sandbox.__byId('acme_notes-panel').classList.contains('open');

process.stdout.write(JSON.stringify(out));
