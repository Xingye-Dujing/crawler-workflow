/* panel-host.js — the classic page's panel host.
 *
 * The bottom dock used to be a hand-written list (`DOCKED_PANELS`) in workflow.js: adding a panel
 * meant editing that list, the toggle wiring and the harness. It is now a projection of the same
 * boot map the React island reads (`GET /api/panels?host=classic`): the server says which panels
 * exist, their order and whether the account hid one; this file only knows how the page opens a
 * panel (the renderer table below) and the one-slot rule.
 *
 * The rule this file exists for: a closed dock must lose its inline height, or the resize handle's
 * height beats the CSS `height: 0` and two panels overlap in the same slot.
 */
var PanelHost = (function () {
    /* id -> the page's own toggle function and its DOM id. The boot map names the panels; this
       table is the classic renderer registry (the island's `shell/registry.ts` is its counterpart).
       `datasets` is the one id whose markup predates the convention (`dataset-panel`). */
    var RENDERERS = {
        console: { trigger: 'toggleConsole', dom: 'console-panel' },
        runs: { trigger: 'toggleRunsPanel', dom: 'runs-panel' },
        exports: { trigger: 'toggleExportsPanel', dom: 'exports-panel' },
        datasets: { trigger: 'toggleDatasetPanel', dom: 'dataset-panel' },
        workflows: { trigger: 'toggleWorkflowsPanel', dom: 'workflows-panel' },
        cookies: { trigger: 'toggleCookiesPanel', dom: 'cookies-panel' },
        lexicon: { trigger: 'toggleLexiconPanel', dom: 'lexicon-panel' },
        schedules: { trigger: 'toggleSchedulesPanel', dom: 'schedules-panel' },
        processes: { trigger: 'toggleProcessesPanel', dom: 'processes-panel' },
        biblio: { trigger: 'toggleBiblioPanel', dom: 'biblio-panel' },
        settings: { trigger: 'toggleSettingsPanel', dom: 'settings-panel' },
    };
    var extra = {};
    var map = null;
    var failure = '';
    /* The status-bar buttons this host builds for panels the page has no markup for, keyed by id. */
    var buttons = {};
    var stream = null;

    function rendererIds() {
        return Object.keys(RENDERERS).concat(Object.keys(extra));
    }

    function spec(id) {
        return RENDERERS[id] || extra[id] || null;
    }

    function panels() {
        return rendererIds().map(function (id) {
            var row = spec(id);
            return { id: id, dom: row.dom, trigger: row.trigger };
        });
    }

    function domIds() {
        return panels().map(function (row) {
            return row.dom;
        });
    }

    function domId(id) {
        var row = spec(id);
        return row ? row.dom : id + '-panel';
    }

    function entry(id) {
        if (!map) return null;
        for (var index = 0; index < map.entries.length; index += 1) {
            if (map.entries[index].id === id) return map.entries[index];
        }
        return null;
    }

    function enabled(id) {
        var row = entry(id);
        return row ? Boolean(row.enabled) : true;
    }

    function isOpen(id) {
        var element = document.getElementById(domId(id));
        return Boolean(element && element.classList.contains('open'));
    }

    function closeDom(id) {
        var element = document.getElementById(domId(id));
        if (!element) return;
        element.classList.remove('open');
        element.style.height = '';
    }

    function closeDock(exceptDomId) {
        dockIds().forEach(function (id) {
            if (domId(id) === exceptDomId) return;
            closeDom(id);
        });
    }

    /* ── a data panel: no page code, one declared operation ─────────────────── */

    /* A dynamically built node cannot rely on the boot pass of `data-i18n`; its label is stamped
       from I18n when the panel opens and the attribute lets a language switch repaint it. The
       fallback keeps the node usable in a harness (and before app.js has run). */
    function label(key, fallback) {
        return typeof I18n === 'undefined' ? fallback : I18n.t(key);
    }

    /* ── the dock's own menu: a data panel the page has no button for ───────── */

    function isDockSchema(row) {
        return ((row && row.placements) || []).some(function (placement) {
            return placement.host === 'classic' && placement.region === 'dock' && placement.renderer === 'schema';
        });
    }

    function ensureButton(row) {
        var id = row.id;
        var button = buttons[id];
        if (!button) {
            button = document.createElement('button');
            button.type = 'button';
            button.className = 'status-btn';
            button.id = 'panel-btn-' + id;
            button.onclick = function () {
                open(id);
            };
            var anchor = document.getElementById('status-zoom');
            if (anchor && anchor.parentNode) anchor.parentNode.insertBefore(button, anchor);
            else if (document.getElementById('status-bar')) document.getElementById('status-bar').appendChild(button);
            else document.body.appendChild(button);
            buttons[id] = button;
        }
        /* A built-in title is a catalogue key; an installed one is a literal. Stamping the key lets
           `I18n.apply()` repaint the button on a language switch like the static ones. */
        var key = String(row.title_key || '');
        if (key) button.setAttribute('data-i18n', key);
        else button.removeAttribute('data-i18n');
        button.textContent = row.title || (key ? label(key, key) : id);
        button.hidden = !row.enabled;
        return button;
    }

    /* One list, the boot map: a panel with a page half keeps its hand-written button (and its own
       toggle); a data panel gets a generated one. Nothing here names a panel. */
    function syncButtons() {
        var live = {};
        if (map) {
            map.entries.forEach(function (row) {
                if (spec(row.id) || !isDockSchema(row)) return;
                live[row.id] = true;
                ensureButton(row);
                /* A panel switched off (or whose pack went off) is closed, not left showing the
                   rows it last read: an open wrapper outlives the right to call its operation. */
                if (!row.enabled) closeDom(row.id);
            });
        }
        Object.keys(buttons).forEach(function (id) {
            if (live[id]) return;
            /* Uninstalled: the map no longer declares it, so the button AND the dock it opened go. */
            var button = buttons[id];
            if (button && button.parentNode) button.parentNode.removeChild(button);
            closeDom(id);
            delete buttons[id];
        });
    }

    function callPanel(id, operation, args) {
        return fetch('/api/panels/' + encodeURIComponent(id) + '/call', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ operation: operation, args: args || {} }),
        }).then(function (response) {
            return response.json().then(function (payload) {
                if (!response.ok || payload.ok === false) {
                    throw new Error(payload.error || 'HTTP ' + response.status);
                }
                return payload.result;
            });
        });
    }

    function ensureGeneric(id, row) {
        var existing = document.getElementById(domId(id));
        if (existing) return existing;
        var anchor = document.getElementById('status-bar');
        var wrapper = document.createElement('div');
        wrapper.id = domId(id);
        wrapper.className = 'dock-generic';
        var head = document.createElement('div');
        head.className = 'console-header';
        var title = document.createElement('span');
        var titleKey = String(row.title_key || '');
        if (titleKey) title.setAttribute('data-i18n', titleKey);
        title.textContent = row.title || (titleKey ? label(titleKey, titleKey) : id);
        head.appendChild(title);
        var actions = document.createElement('div');
        actions.className = 'console-actions';
        var close = document.createElement('button');
        close.className = 'panel-close';
        close.setAttribute('data-i18n', 'stats.close');
        close.textContent = label('stats.close', 'Close');
        close.onclick = function () {
            closeDom(id);
        };
        actions.appendChild(close);
        head.appendChild(actions);
        wrapper.appendChild(head);
        var body = document.createElement('div');
        body.id = id + '-body';
        body.className = 'dock-generic-body';
        wrapper.appendChild(body);
        if (anchor && anchor.parentNode) anchor.parentNode.insertBefore(wrapper, anchor);
        else document.body.appendChild(wrapper);
        return wrapper;
    }

    function paintText(container, value) {
        container.textContent = '';
        var line = document.createElement('p');
        line.textContent = String(value);
        container.appendChild(line);
    }

    function paintKey(container, key, fallback) {
        container.textContent = '';
        var line = document.createElement('p');
        line.setAttribute('data-i18n', key);
        line.textContent = label(key, fallback);
        container.appendChild(line);
    }

    function paintTable(container, rows, columns) {
        container.textContent = '';
        if (!rows.length) return paintKey(container, 'panel.schema.empty', 'No data');
        var table = document.createElement('table');
        var head = document.createElement('tr');
        columns.forEach(function (name) {
            var cell = document.createElement('th');
            cell.textContent = name;
            head.appendChild(cell);
        });
        table.appendChild(head);
        rows.forEach(function (row) {
            var line = document.createElement('tr');
            columns.forEach(function (name) {
                var cell = document.createElement('td');
                var value = row[name];
                cell.textContent =
                    value === null || value === undefined
                        ? ''
                        : typeof value === 'object'
                          ? JSON.stringify(value)
                          : String(value);
                line.appendChild(cell);
            });
            table.appendChild(line);
        });
        container.appendChild(table);
        return undefined;
    }

    function rowsOf(answer) {
        if (Array.isArray(answer)) return answer;
        if (answer && typeof answer === 'object') {
            var names = ['rows', 'items', 'entries', 'results', 'files', 'data'];
            for (var index = 0; index < names.length; index += 1) {
                if (Array.isArray(answer[names[index]])) return answer[names[index]];
            }
        }
        return [];
    }

    function paint(container, view, answer, columns) {
        if (view === 'detail') {
            container.textContent = '';
            var row = answer && typeof answer === 'object' ? answer : {};
            Object.keys(row).forEach(function (key) {
                var value = row[key];
                if (value !== null && typeof value === 'object') return;
                var line = document.createElement('div');
                var label = document.createElement('strong');
                label.textContent = key + ': ';
                line.appendChild(label);
                var valueText = document.createElement('span');
                valueText.textContent = String(value);
                line.appendChild(valueText);
                container.appendChild(line);
            });
            return;
        }
        if (view === 'stats') {
            container.textContent = '';
            var numbers = answer && typeof answer === 'object' ? answer : {};
            Object.keys(numbers).forEach(function (key) {
                if (typeof numbers[key] !== 'number') return;
                var card = document.createElement('div');
                card.className = 'blk-stat';
                var value = document.createElement('span');
                value.className = 'blk-value';
                value.textContent = String(numbers[key]);
                var label = document.createElement('span');
                label.className = 'blk-label';
                label.textContent = key;
                card.appendChild(value);
                card.appendChild(label);
                container.appendChild(card);
            });
            return;
        }
        var rows = rowsOf(answer);
        var names = Array.isArray(columns) && columns.length ? columns : Object.keys(rows[0] || {});
        paintTable(container, rows, names);
    }

    function renderGeneric(id, row) {
        var body = document.getElementById(id + '-body');
        var schema = row.schema || {};
        var operation = schema.operation || (row.resources || [])[0] || '';
        if (!operation) {
            if (body) paintKey(body, 'panel.schema.noOperation', 'This panel declared no operation to read');
            return Promise.resolve();
        }
        if (body) paintKey(body, 'panel.loadingData', 'Loading data…');
        return callPanel(id, operation, {})
            .then(function (answer) {
                if (body) paint(body, schema.view || 'list', answer, schema.columns);
            })
            .catch(function (error) {
                if (body) paintText(body, String((error && error.message) || error));
            });
    }

    function trigger(id) {
        var row = spec(id);
        if (!row) return false;
        var fn = window[row.trigger];
        if (typeof fn !== 'function') return false;
        fn();
        return true;
    }

    function register(id, row) {
        if (RENDERERS[id] || extra[id]) return;
        extra[id] = row || {};
    }

    function open(id) {
        if (!enabled(id)) return false;
        var row = spec(id);
        if (!row) {
            /* A panel with no page half: the boot map must declare a data renderer in the DOCK for
               this host. A settings/floating placement is drawn somewhere else and has no slot. */
            var data = entry(id);
            var placement = ((data && data.placements) || []).filter(function (item) {
                return item.host === 'classic' && item.region === 'dock';
            })[0];
            if (!placement || placement.renderer !== 'schema') return false;
            if (isOpen(id)) {
                closeDom(id);
                return true;
            }
            closeDock('');
            ensureGeneric(id, data).classList.add('open');
            void renderGeneric(id, data);
            return true;
        }
        if (isOpen(id)) return trigger(id);
        // Check the renderer exists BEFORE closing the others: a panel with no page half must not
        // leave the dock empty.
        if (typeof window[row.trigger] !== 'function') return false;
        closeDock('');
        return trigger(id);
    }

    function dockIds() {
        if (!map) return rendererIds();
        var out = [];
        map.entries.forEach(function (row) {
            var dock = row.placements.some(function (placement) {
                return placement.host === 'classic' && placement.region === 'dock';
            });
            if (dock) out.push(row.id);
        });
        return out;
    }

    function triggerNodes(id) {
        var row = spec(id);
        if (!row) return [];
        return document.querySelectorAll('[onclick*="' + row.trigger + '()"]');
    }

    function showTrigger(id, visible) {
        var nodes = triggerNodes(id);
        for (var index = 0; index < nodes.length; index += 1) nodes[index].hidden = !visible;
    }

    function apply() {
        if (!map) return;
        rendererIds().forEach(function (id) {
            /* A hand-written button follows the map both ways: a panel hidden from the account is
               hidden, and one enabled again is shown again (a hide-only pass left it gone until a
               reload). An id the map does not declare is not drawn by this host at all. */
            var row = entry(id);
            var visible = Boolean(row && row.enabled);
            if (!visible) closeDom(id);
            showTrigger(id, visible);
        });
        syncButtons();
    }

    function parse(wire) {
        if (!wire || typeof wire !== 'object' || Number(wire.api) !== 1 || !Array.isArray(wire.entries)) {
            throw new Error('the panel map is unusable');
        }
        return wire;
    }

    function canFetch() {
        /* A harness runs the page with a stubbed `fetch` and a `location` without a protocol; it
           must not consume the scenario's first request with the panel map. A real page has http(s). */
        if (typeof fetch !== 'function' || typeof location === 'undefined') return false;
        return /^https?:$/.test(String(location.protocol || ''));
    }

    function load() {
        if (!canFetch()) return Promise.resolve(null);
        return fetch('/api/panels?host=classic', { headers: { Accept: 'application/json' } })
            .then(function (response) {
                if (!response.ok) throw new Error('panel map ' + response.status);
                return response.json();
            })
            .then(function (wire) {
                map = parse(wire);
                apply();
                return map;
            })
            .catch(function (error) {
                failure = String((error && error.message) || error);
                if (typeof console !== 'undefined' && console.warn) {
                    console.warn('PanelHost: ' + failure);
                }
                return null;
            });
    }

    /* The server publishes panel.changed when a pack is installed, enabled or removed, or the
       layout moves. One refetch per message; the map's rev decides whether anything really moved. */
    function watch() {
        if (stream || typeof EventSource === 'undefined' || !canFetch()) return;
        /* Same subpath rule as every /api fetch: EventSource does not pass through the
           page's fetch wrapper, so the page's own prefix has to be applied here. */
        var eventsUrl = typeof window.__cu === 'function' ? window.__cu('/api/panels/events') : '/api/panels/events';
        stream = new EventSource(eventsUrl);
        stream.addEventListener('message', function () {
            void load();
        });
    }

    var ready = load().then(function (wire) {
        watch();
        return wire;
    });

    return {
        register: register,
        panels: panels,
        rendererIds: rendererIds,
        domIds: domIds,
        dockIds: dockIds,
        entry: entry,
        enabled: enabled,
        isOpen: isOpen,
        open: open,
        toggle: open,
        closeDock: closeDock,
        renderGeneric: renderGeneric,
        apply: apply,
        ready: function () {
            return ready;
        },
        failure: function () {
            return failure;
        },
    };
})();
