/* Multi-select for the management panels.
 *
 * Selection is a VIEW state: it lives here, never in canvas.getState(), an undo entry or a
 * workflow file. Every destructive or download decision still belongs to the server — this
 * module only collects typed keys and calls the same endpoints the per-row buttons use.
 */

var PanelBatch = {
    _configs: {
        'exports-panel': {
            body: 'exports-mgr-body',
            row: 'tr.exports-tree-file',
            folder: 'tr.exports-tree-folder',
            kind: 'export',
        },
        'dataset-panel': {
            body: 'dataset-mgr-body',
            row: 'tr',
            folder: '',
            kind: 'dataset',
        },
    },

    _state: {},

    init() {
        const self = this;
        Object.keys(this._configs).forEach(function (id) {
            const cfg = self._configs[id];
            self._state[id] = new Set();
            const body = document.getElementById(cfg.body);
            if (!body) return;
            body.addEventListener('change', function (event) {
                const target = event && event.target;
                if (!target || !target.classList || !target.classList.contains('batch-check')) return;
                const key = String(target.getAttribute('data-batch-key') || '');
                if (key) self.toggle(id, key);
            });
            if (typeof MutationObserver !== 'undefined') {
                const observer = new MutationObserver(function () { self.decorate(id); });
                observer.observe(body, { childList: true, subtree: true });
            }
            self.decorate(id);
            self.toolbar(id);
        });
    },

    toolbar(id) {
        const panel = document.getElementById(id);
        if (!panel || panel.querySelector('.batch-bar')) return;
        const actions = panel.querySelector('.console-actions');
        if (!actions) return;
        const bar = document.createElement('span');
        bar.className = 'batch-bar';
        /* Every word carries data-i18n so a language switch repaints it like the static header.
           Only the count is dynamic, so paint() writes into that span alone. */
        bar.innerHTML =
            '<span class="batch-count"><span data-i18n="batch.selected">' + I18n.t('batch.selected') + '</span>: ' +
            '<span data-batch-count>0</span></span>' +
            '<button type="button" class="panel-close" data-i18n="batch.download" onclick="PanelBatch.download(\'' + id + '\')">' +
            I18n.t('batch.download') + '</button>' +
            '<button type="button" class="panel-close danger" data-i18n="batch.remove" onclick="PanelBatch.remove(\'' + id + '\')">' +
            I18n.t('batch.remove') + '</button>' +
            '<button type="button" class="panel-close" data-i18n="batch.clear" onclick="PanelBatch.clear(\'' + id + '\')">' +
            I18n.t('batch.clear') + '</button>';
        actions.insertBefore(bar, actions.firstChild);
    },

    decorate(id) {
        const cfg = this._configs[id];
        const body = document.getElementById(cfg ? cfg.body : '');
        if (!body) return;
        const self = this;
        const rows = Array.prototype.slice.call(body.querySelectorAll(cfg.row));
        if (cfg.folder) rows.push.apply(rows, Array.prototype.slice.call(body.querySelectorAll(cfg.folder)));
        rows.forEach(function (row) {
            if (row.getAttribute('data-batch-decorated')) return;
            const key = String(row.getAttribute('data-batch-key') || '');
            if (!key) return;
            const cell = row.querySelector('td');
            if (!cell) return;
            const box = document.createElement('input');
            box.type = 'checkbox';
            box.className = 'batch-check';
            box.setAttribute('data-batch-key', key);
            box.setAttribute('aria-label', I18n.t('batch.select'));
            box.setAttribute('data-i18n-aria-label', 'batch.select');
            box.checked = self._state[id].has(key);
            cell.appendChild(box);
            row.setAttribute('data-batch-decorated', '1');
        });
        this.paint(id);
    },

    paint(id) {
        const cfg = this._configs[id];
        const panel = document.getElementById(id);
        // A folder marker is a selection shortcut, not a download target. Counting it made the
        // toolbar say 3 while the ZIP contained 2 files.
        let count = 0;
        this._state[id]?.forEach(function (key) {
            if (key.indexOf('__folder__:') !== 0) count += 1;
        });
        if (panel) {
            const label = panel.querySelector('[data-batch-count]');
            if (label) label.textContent = String(count);
        }
        const body = document.getElementById(cfg ? cfg.body : '');
        if (!body) return;
        const chosen = this._state[id];
        Array.prototype.slice.call(body.querySelectorAll('.batch-check')).forEach(function (box) {
            const key = String(box.getAttribute('data-batch-key') || '');
            box.checked = !!(key && chosen.has(key));
        });
    },

    toggle(id, key) {
        const cfg = this._configs[id];
        const chosen = this._state[id];
        if (!chosen || !key) return;
        if (key.indexOf('__folder__:') === 0) {
            const groupId = key.slice('__folder__:'.length);
            const group = ((typeof exportsManager !== 'undefined' && exportsManager._groups) || []).find(
                function (row) { return row.id === groupId; }
            );
            const files = ((group && group.files) || []).filter(function (row) { return row.downloadable !== false; });
            const add = !chosen.has(key);
            const self = this;
            files.forEach(function (row) {
                const fileKey = JSON.stringify([row.name, groupId]);
                if (add) chosen.add(fileKey);
                else chosen.delete(fileKey);
                self._syncBox(id, fileKey, add);
            });
            if (add) chosen.add(key);
            else chosen.delete(key);
        } else if (chosen.has(key)) {
            chosen.delete(key);
        } else {
            chosen.add(key);
        }
        this.paint(id);
    },

    _syncBox(id, key, checked) {
        const body = document.getElementById(this._configs[id].body);
        if (!body) return;
        const boxes = Array.prototype.slice.call(body.querySelectorAll('.batch-check'));
        for (let i = 0; i < boxes.length; i += 1) {
            if (String(boxes[i].getAttribute('data-batch-key') || '') === key) {
                boxes[i].checked = !!checked;
                return;
            }
        }
    },

    clear(id) {
        const chosen = this._state[id];
        if (!chosen) return;
        chosen.clear();
        this.paint(id);
    },

    _items(id) {
        const chosen = this._state[id] || new Set();
        const out = [];
        chosen.forEach(function (key) {
            if (key.indexOf('__folder__:') === 0) return;
            try {
                out.push(JSON.parse(key));
            } catch (e) {
                /* a hand-edited checkbox value is not a download target */
            }
        });
        return out;
    },

    async download(id) {
        const cfg = this._configs[id];
        const items = this._items(id);
        if (!items.length) {
            showToast(I18n.t('batch.empty'));
            return;
        }
        const path = cfg.kind === 'export' ? '/api/exports/download-batch' : '/api/data/datasets/download-batch';
        const body = cfg.kind === 'export' ? { items: items } : { ids: items.map(function (row) { return row[0]; }) };
        try {
            const response = await fetch(window.__cu(path), {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-Lang': I18n.lang || 'zh' },
                body: JSON.stringify(body),
            });
            const type = (response.headers.get('Content-Type') || '').toLowerCase();
            if (type.indexOf('application/json') >= 0) {
                const result = await response.json();
                throw new Error((result && result.error) || I18n.t('batch.failed'));
            }
            const blob = await response.blob();
            const url = URL.createObjectURL(blob);
            const link = document.createElement('a');
            link.href = url;
            link.download = cfg.kind === 'export' ? 'exports.zip' : 'datasets.zip';
            document.body.appendChild(link);
            link.click();
            document.body.removeChild(link);
            setTimeout(function () { URL.revokeObjectURL(url); }, 60000);
            showToast(I18n.t('batch.done').replace('{n}', items.length));
        } catch (error) {
            showToast(I18n.t('batch.failed') + ': ' + (error.message || error));
        }
    },

    async remove(id) {
        const cfg = this._configs[id];
        const items = this._items(id);
        if (!items.length) {
            showToast(I18n.t('batch.empty'));
            return;
        }
        const go = await showDialog({
            message: I18n.t('batch.confirm').replace('{n}', items.length),
            buttons: [
                { label: I18n.t('dialog.cancel'), value: null },
                { label: I18n.t('batch.remove'), value: 'go', primary: true },
            ],
        });
        if (go !== 'go') return;
        let removed = 0;
        let refused = 0;
        for (let i = 0; i < items.length; i += 1) {
            const row = items[i];
            const url = cfg.kind === 'export'
                ? '/api/exports/delete'
                : '/api/data/datasets/' + encodeURIComponent(row[0]);
            const options = cfg.kind === 'export'
                ? {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json', 'X-Lang': I18n.lang || 'zh' },
                    body: JSON.stringify(row[1] ? { name: row[0], group: row[1] } : { name: row[0] }),
                }
                : { method: 'DELETE', headers: { 'X-Lang': I18n.lang || 'zh' } };
            try {
                const response = await fetch(window.__cu(url), options);
                const result = await response.json();
                if (result.ok) removed += 1;
                else refused += 1;
            } catch (e) {
                refused += 1;
            }
        }
        showToast(I18n.t('batch.removed').replace('{n}', removed).replace('{skipped}', refused));
        this.clear(id);
        if (cfg.kind === 'export' && typeof exportsManager !== 'undefined') exportsManager.refresh();
        if (cfg.kind === 'dataset' && typeof datasetManager !== 'undefined') datasetManager.refresh();
    },
};

/* The page's own boot() list is frozen and cannot grow; this listener is one owner per concern
   and the harness calls PanelBatch.init() directly. */
document.addEventListener('DOMContentLoaded', function () { PanelBatch.init(); });
