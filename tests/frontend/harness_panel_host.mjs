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
            {
                id: 'acme_bare',
                title: 'Acme bare',
                enabled: true,
                placements: [{ host: 'classic', region: 'dock', renderer: 'schema' }],
                schema: { view: 'list' },
                resources: [],
            },
            {
                id: 'acme_off',
                title: 'Acme off',
                enabled: false,
                placements: [{ host: 'classic', region: 'dock', renderer: 'schema' }],
                schema: { view: 'list', operation: 'acme.off' },
                resources: ['acme.off'],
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
    /* The page's translation table; a key is enough here, the harness checks which one is asked. */
    I18n: { t: (key) => key },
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

/* 1b. The dock's menu is the map: a data panel gets a generated button, a page-backed one keeps
 *     its hand-written markup, and a disabled entry's button is hidden. Nothing names a panel. */
const notesButton = sandbox.__byId('panel-btn-acme_notes');
out.menuButton = notesButton.textContent;
out.menuVisible = notesButton.hidden === false;
out.menuHidden = sandbox.__byId('panel-btn-acme_off').hidden === true;
out.noDuplicate = !sandbox.document.registry.has('panel-btn-console');

/* 2. A data panel builds its DOM and renders the operation's rows — opened from its own button. */
/* The stub's getElementById invents any id, so declare the wrapper absent first, exactly as a
   freshly loaded page answers: otherwise the host's own "does it exist?" probe receives a phantom
   node and the assertions below would inspect an element the host never built. */
sandbox.document.absent.add('acme_notes-panel');
notesButton.onclick();
sandbox.document.absent.delete('acme_notes-panel');
const element = sandbox.__byId('acme_notes-panel');
const opened = element.classList.contains('open');
out.genericOpened = opened === true;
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

/* 5. The text the host draws comes from the catalogue, not from a literal in this file. */
const close = element.querySelector('.panel-close');
out.closeKey = close ? close.getAttribute('data-i18n') : '';
sandbox.document.absent.add('acme_bare-panel');
sandbox.PanelHost.open('acme_bare');
sandbox.document.absent.delete('acme_bare-panel');
const bare = sandbox.__byId('acme_bare-panel').querySelector('.dock-generic-body');
out.noOperationKey = bare ? (bare.querySelector('p') || {}).getAttribute?.('data-i18n') || '' : '';

process.stdout.write(JSON.stringify(out));
