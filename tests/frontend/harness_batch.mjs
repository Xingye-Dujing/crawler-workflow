/* Drives the real panels/batch.js against a stub page: selection, folder select and the
 * two batch endpoints. Usage: node harness_batch.mjs <jsDir>
 */
import fs from 'node:fs';
import vm from 'node:vm';

import { baseSandbox, fixWindow } from './harness_dom.mjs';
import { loadPageScripts } from './page_scripts.mjs';

const jsDir = process.argv[2];
const sandbox = baseSandbox();
vm.createContext(sandbox);
fixWindow(vm, sandbox);

const I18N = {
    'batch.selected': 'Selected',
    'batch.select': 'Select this row',
    'batch.download': 'Download selected',
    'batch.remove': 'Delete selected',
    'batch.clear': 'Clear selection',
    'batch.empty': 'Nothing selected',
    'batch.confirm': 'Delete {n} selected item(s)? This cannot be undone.',
    'batch.done': 'Batch download started ({n} items)',
    'batch.failed': 'Batch download failed',
    'batch.removed': 'Deleted {n}, skipped {skipped}',
    'dialog.cancel': 'Cancel',
};
sandbox.I18n = { lang: 'en', t: (key) => I18N[key] || key };
sandbox.escapeHtml = (value) => String(value);
sandbox.window.__cu = (path) => path;
sandbox.URL = { createObjectURL: () => 'blob:batch', revokeObjectURL() {} };
sandbox.CSRF_TOKEN = '';
const toasts = [];
const dialogs = [];
sandbox.showToast = (message) => toasts.push(message);
sandbox.showDialog = async (options) => {
    dialogs.push(options);
    return 'go';
};
const calls = [];
sandbox.fetch = async (url, options) => {
    calls.push({ url, options: options || {} });
    if (String(url).indexOf('download-batch') >= 0) {
        return {
            headers: { get: () => 'application/zip' },
            json: async () => ({ ok: false }),
            blob: async () => ({ size: 42 }),
        };
    }
    return { headers: { get: () => 'application/json' }, json: async () => ({ ok: true }) };
};
sandbox.setTimeout = (fn) => { fn(); return 1; };
sandbox.clearTimeout = () => {};

loadPageScripts(sandbox, { jsDir, only: ['panels/batch.js'] });

const document = sandbox.document;
const makePanel = (id, bodyId, rows) => {
    const panel = document.createElement('div');
    panel.setAttribute('id', id);
    const header = document.createElement('div');
    header.className = 'console-header';
    const actions = document.createElement('div');
    actions.className = 'console-actions';
    header.appendChild(actions);
    panel.appendChild(header);
    const body = document.createElement('div');
    body.setAttribute('id', bodyId);
    rows.forEach((key, index) => {
        const tr = document.createElement('tr');
        tr.className = bodyId === 'exports-mgr-body'
            ? (index === 2 ? 'exports-tree-folder' : 'exports-tree-file')
            : '';
        tr.setAttribute('data-batch-key', key);
        const td = document.createElement('td');
        tr.appendChild(td);
        body.appendChild(tr);
    });
    panel.appendChild(body);
    document.body.appendChild(panel);
    return { panel, body, header, actions };
};

const group = { id: 'run-1', files: [{ name: 'a.csv' }, { name: 'b.csv' }, { name: 'c.html', downloadable: false }] };
sandbox.exportsManager = { _groups: [group], refresh() { calls.push({ url: 'refresh:exports' }); } };
sandbox.datasetManager = { refresh() { calls.push({ url: 'refresh:datasets' }); } };

const exportsPanel = makePanel('exports-panel', 'exports-mgr-body', [
    JSON.stringify(['a.csv', 'run-1']),
    JSON.stringify(['b.csv', 'run-1']),
    '__folder__:run-1',
]);
const datasetPanel = makePanel('dataset-panel', 'dataset-mgr-body', [JSON.stringify(['d1'])]);
sandbox.PanelBatch.init();

const out = {};
out.toolbars = [
    !!exportsPanel.actions.querySelector('.batch-bar'),
    !!datasetPanel.actions.querySelector('.batch-bar'),
];
out.toolbarFirst = exportsPanel.actions.firstElementChild?.className === 'batch-bar';
out.i18nAttrs = Array.from(exportsPanel.actions.querySelectorAll('[data-i18n]')).map((el) => el.dataset.i18n);
out.checkboxes = exportsPanel.body.querySelectorAll('.batch-check').length;

sandbox.PanelBatch.toggle('exports-panel', JSON.stringify(['a.csv', 'run-1']));
out.afterOne = sandbox.PanelBatch._state['exports-panel'].size;
sandbox.PanelBatch.toggle('exports-panel', '__folder__:run-1');
out.afterFolder = Array.from(sandbox.PanelBatch._state['exports-panel']).sort();
out.folderSkipsUndownloadable = out.afterFolder.includes(JSON.stringify(['c.html', 'run-1'])) === false;
const countEl = exportsPanel.actions.querySelector('[data-batch-count]');
out.countLabel = countEl ? String(countEl.textContent) : 'MISSING:' + String(exportsPanel.header.innerHTML).slice(0, 200);
out.itemCount = sandbox.PanelBatch._items('exports-panel').length;

calls.length = 0;
await sandbox.PanelBatch.download('exports-panel');
out.download = {
    url: calls[0] && calls[0].url,
    method: calls[0] && calls[0].options.method,
    names: JSON.parse(calls[0].options.body).items.map((row) => row[0]).sort(),
    toast: toasts[toasts.length - 1],
};

sandbox.PanelBatch.toggle('dataset-panel', JSON.stringify(['d1']));
calls.length = 0;
toasts.length = 0;
await sandbox.PanelBatch.remove('dataset-panel');
out.remove = {
    dialogs: dialogs.length,
    url: calls[0] && calls[0].url,
    method: calls[0] && calls[0].options.method,
    toast: toasts[toasts.length - 1],
    cleared: sandbox.PanelBatch._state['dataset-panel'].size,
};

fs.writeFileSync(1, JSON.stringify(out));
