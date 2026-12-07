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
/* The page's own status-bar button for a page-backed panel: the host must be able to hide it AND
   show it again from the map, so the fixture carries the real `onclick` attribute the selector
   reads, not a registry entry invented for the test. */
const statusBar = sandbox.__byId('status-bar');
const consoleButton = sandbox.document.createElement('button');
consoleButton.id = 'btn-console';
consoleButton.setAttribute('onclick', 'toggleConsole()');
statusBar.appendChild(consoleButton);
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

/* 6. The map is the authority BOTH ways for a page-backed panel: a disabled entry hides its
 *    hand-written button, and enabling it again shows the same button (a hide-only pass left it
 *    gone until a reload). */
const consoleRow = answers['/api/panels'].entries.find((row) => row.id === 'console');
out.triggerShown = consoleButton.hidden === false;
consoleRow.enabled = false;
sandbox.PanelHost.apply();
out.triggerHidden = consoleButton.hidden === true;
consoleRow.enabled = true;
sandbox.PanelHost.apply();
out.triggerShownAgain = consoleButton.hidden === false;

/* 7. A data panel switched off closes its dock (its operation is off too), and enabling it again
 *    leaves its button usable. */
const notesRow = answers['/api/panels'].entries.find((row) => row.id === 'acme_notes');
sandbox.PanelHost.open('acme_notes');
notesRow.enabled = false;
sandbox.PanelHost.apply();
out.disabledClosed = !sandbox.__byId('acme_notes-panel').classList.contains('open');
out.disabledButton = sandbox.__byId('panel-btn-acme_notes').hidden === true;
notesRow.enabled = true;
sandbox.PanelHost.apply();
out.reenabledButton = sandbox.__byId('panel-btn-acme_notes').hidden === false;

/* 8. Uninstalled while open: the map no longer declares it, so the button AND the dock it opened
 *    are removed — a stale wrapper would keep showing rows the account may no longer read. */
sandbox.PanelHost.open('acme_notes');
const entries = answers['/api/panels'].entries;
entries.splice(
    entries.findIndex((row) => row.id === 'acme_notes'),
    1,
);
sandbox.PanelHost.apply();
out.removedClosed = !sandbox.__byId('acme_notes-panel').classList.contains('open');
out.removedButton = !sandbox.document.registry.has('panel-btn-acme_notes');

process.stdout.write(JSON.stringify(out));
