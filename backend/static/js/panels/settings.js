/* Node settings panel: the dock that opens on a node, the source panel, the field renderers every
   node shares (input / select / checkbox), the resume and output panels, and the rule for which
   process nodes really call a model.
 *
 * Split out of workflow.js as `panels/settings.js`, then cut again on 2026-10-29 by node type:
 * `panels/node-analysis.js`, `panels/node-biblio.js` and `panels/node-chart.js` hold each node's own
 * option lists and form. Every name across those four files is still a page global, because inline
 * `onclick="…"` handlers call it by name; `tests/frontend/splits.json` declares the four as
 * companions of this file so a harness naming one receives all five. */
/* Every control the source panel builds writes exactly one node parameter, and
   the parameter's *name* arrives over the network with the rest of the matrix.
   The handlers are written as inline JS, so a key has to look like an
   identifier: the parity test pins the shape on the Python side, and the guard
   here is what stops a payload that ever stops matching it from becoming a
   script. Values never go through this — they are HTML-escaped where they are
   printed. */
var ID_SHAPE = /^[\w.-]{1,64}$/;

function paramCall(nodeId, key, expr) {
    if (!ID_SHAPE.test(String(nodeId)) || !ID_SHAPE.test(String(key))) return '';
    return "updateParam('" + nodeId + "','" + key + "'," + expr + ')';
}

function numberCall(nodeId, key, fallback) {
    /* The fallback travels as a number the panel itself showed, never as the
       payload's own text: an empty box means "put that back", while a typed 0 is
       a real choice (0 分片 = 不分片, 0 评论预览 = 跳过评论面板) and stays 0. */
    if (!ID_SHAPE.test(String(nodeId)) || !ID_SHAPE.test(String(key))) return '';
    var safe = typeof fallback === 'number' && isFinite(fallback) ? fallback : 0;
    return (
        "updateParam('" +
        nodeId +
        "','" +
        key +
        "',isNaN(parseInt(this.value,10)) ? " +
        safe +
        ' : parseInt(this.value,10))'
    );
}

function reopenCall(nodeId) {
    return ID_SHAPE.test(String(nodeId)) ? ";openSettings('" + nodeId + "')" : '';
}

/* The fields that name *which login* a crawl asks, shown one at a time.

   A node declares a Selenium 账号 and a CatBus 账号; only the one its 采集方式 will read can be filled
   in honestly, and a panel showing both would have the user pick a session for a crawl that never
   looks at it. 采集方式 itself always stays: an unreachable backend is greyed and named on its option
   (``Capabilities.backendState``), because a canvas that STORED the value must show what it holds —
   removing the field would make the panel read as Selenium while the run starts the other one. */
function visibleSourceFields(fields, p) {
    var catbus = String(p.backend || '') === 'catbus';
    return fields.filter(function (f) {
        /* 采集引擎 is rendered above the 采集内容 selector from the platform's engine list, so the
           stored backend keeps one control on screen even though every shared form declares it.
           A payload that predates the engine dimension has no such list; the old in-form select is
           the only control then, and hiding it would leave the stored backend invisible. */
        if (f.key === 'backend') return !Capabilities.engines(String(p.platform || '')).length;
        if (f.key === 'catbus_account') return catbus;
        if (f.key === 'account') return !catbus;
        return true;
    });
}

/* Switching the engine is a change of WHAT this node runs, not a cosmetic filter: if the stored mode
   is not offered by the new engine, the node's ``collect`` moves to the mode the panel will show (the
   engine's first runnable one) in the same write, so the saved canvas and the panel never disagree. */
function setSourceBackend(nodeId, value) {
    if (!ID_SHAPE.test(String(nodeId))) return;
    var node = canvas.nodes[nodeId];
    if (!node) return;
    var params = node.params || {};
    var platform = String(params.platform || '');
    var current = String(params.collect || params.mode || '');
    var offered = Capabilities.modes(platform, value);
    var keys = offered.map(function (m) { return m.key; });
    if (keys.length && keys.indexOf(current) < 0) {
        var fallback = Capabilities.mode(platform, current, value);
        if (fallback && fallback.key !== current) updateParam(nodeId, 'collect', fallback.key);
    }
    updateParam(nodeId, 'backend', value);
}

function sourcePanelHtml(nodeId, p) {
    if (!Capabilities.ready()) {
        return (
            '<div class="settings-group">' +
            '<div style="font-size:11px;color:var(--text-dim);margin-bottom:6px;">' +
            I18n.t('settings.capFailed') +
            '</div>' +
            '<button class="menu-btn" type="button" onclick="reloadCapabilities()">' +
            I18n.t('btn.retry') +
            '</button></div>'
        );
    }
    var platform = String(p.platform || '');
    var backend = String(p.backend || '') || Capabilities.defaultBackend(platform);
    var pick = ID_SHAPE.test(String(nodeId)) ? "selectSourcePlatform('" + nodeId + "',this.value)" : '';
    var html = sourceSelectHtml(
        nodeId,
        'settings.platform',
        Capabilities.platforms().map(function (entry) {
            return { value: entry.platform, labelKey: entry.labelKey || 'platform.' + entry.platform };
        }),
        platform,
        pick
    );
    /* 平台 → 引擎 → 功能, in that order. The engine is a first-class choice: it decides which
       functions the next select offers, and a stored choice the adapter no longer supports stays on
       screen, greyed and named, rather than being replaced by Selenium behind the user's back. */
    var engines = Capabilities.engines(platform);
    if (engines.length) {
        var engineOptions = engines.map(function (e) {
            var unavailable = e.available === false;
            return {
                value: e.key,
                labelKey: e.labelKey,
                disabled: unavailable,
                labelSuffix: unavailable ? '（' + I18n.t(e.reasonKey || 'settings.backendProbeFailed') + '）' : '',
            };
        });
        if (
            backend &&
            !engineOptions.some(function (o) {
                return o.value === backend;
            })
        ) {
            var gone = Capabilities.engine(platform, backend);
            engineOptions.push({
                value: backend,
                labelKey: '',
                disabled: true,
                labelSuffix: '（' + I18n.t((gone && gone.reasonKey) || 'settings.backendUnknown') + '）',
            });
        }
        html += sourceSelectHtml(
            nodeId,
            'settings.crawlEngine',
            engineOptions,
            backend,
            ID_SHAPE.test(String(nodeId)) ? "setSourceBackend('" + nodeId + "',this.value)" : ''
        );
        html +=
            '<div class="settings-group"><div style="font-size:11px;color:var(--text-dim);margin-top:-2px;">' +
            I18n.t('settings.engineHint') +
            '</div></div>';
    }
    var mode = Capabilities.mode(platform, p.collect || p.mode, backend);
    if (!mode) {
        /* A platform × engine with no functions cannot be crawled, and the run
           would say so too — but saying it while the panel is open beats letting
           the user fill a form and find out later. The engine's own reason is
           quoted when it has one (no Node, adapter not installed, platform not
           listed, nothing runnable). */
        var engine = Capabilities.engine(platform, backend);
        var engineWhy =
            engine && engine.available === false ? I18n.t(engine.reasonKey || 'settings.backendProbeFailed') : '';
        return (
            html +
            '<div class="settings-group" style="font-size:11px;color:var(--text-dim);">' +
            I18n.t('settings.capNoMode') +
            (engineWhy ? '（' + engineWhy + '）' : '') +
            '</div>'
        );
    }
    var offeredModes = Capabilities.modes(platform, backend);
    var wantedMode = String(p.collect || p.mode || '');
    if (offeredModes.length > 1) {
        /* One mode is not a choice: WeChat offers a single form, and a select
           with one option only makes the panel look unfinished. */
        /* Cloud hiding, in one place: a mode this MACHINE cannot run (the server's own
           verdict, payload.machine) gets no option at all — the hongguo comment harvest
           needs a Windows desktop EXE, so a cloud host must not even see the entry. A
           node restored with such a mode STORED still shows it below, disabled and named,
           so the panel never paints another function over what is written. Engine-cell
           trouble is different: it stays visible-disabled with its reason, because that
           is repairable here rather than a wrong machine. */
        var modeOptions = [];
        offeredModes.forEach(function (m) {
            if (!Capabilities.runnable(m)) return;
            var runnable = Capabilities.cellRunnable(m, backend);
            modeOptions.push({
                value: m.key,
                labelKey: m.labelKey,
                disabled: !runnable,
                labelSuffix: runnable ? '' : '（' + Capabilities.modeRefusal(platform, m, backend) + '）',
            });
        });
        if (
            wantedMode &&
            !modeOptions.some(function (o) {
                return o.value === wantedMode;
            })
        ) {
            /* The stored function is either not in this engine's list at all (an old canvas, or a cell
               CatBus dropped) or the machine cannot run it (a cloud host holding a desktop node). Keep
               it visible and named with its own refusal: removing it would paint a different
               function as if it were the one written, which is the mismatch this panel exists to
               prevent. The run refuses the stored key by name until the user picks another. */
            var storedMode = null;
            for (var i = 0; i < offeredModes.length; i++) {
                if (offeredModes[i].key === wantedMode) storedMode = offeredModes[i];
            }
            var storedWhy = (storedMode && Capabilities.modeRefusal(platform, storedMode, backend)) || I18n.t('settings.backendNoCell');
            modeOptions.unshift({
                value: wantedMode,
                labelKey: '',
                disabled: true,
                labelSuffix: '（' + storedWhy + '）',
            });
        }
        html += sourceSelectHtml(
            nodeId,
            'settings.collect',
            modeOptions,
            mode.key,
            paramCall(nodeId, 'collect', 'this.value') + reopenCall(nodeId)
        );
    }
    var fields = visibleSourceFields(Capabilities.fields(platform, mode.key, backend), p);
    for (var i = 0; i < fields.length; i++) {
        html += sourceFieldHtml(nodeId, fields[i], p[fields[i].key], p);
    }
    if (mode.noteKey) {
        html +=
            '<div class="settings-group"><div style="font-size:11px;color:var(--text-dim);margin-bottom:6px;">' +
            I18n.t(mode.noteKey) +
            '</div>';
        /* A button the page cannot service is worse than no button, and the name
           arrives over the network: it has to both look like a function name and
           resolve to one before it is wired to a click. */
        if (mode.actionKey && ID_SHAPE.test(String(mode.actionJs)) && typeof window[mode.actionJs] === 'function') {
            html +=
                '<button class="menu-btn" type="button" onclick="' +
                escapeHtml(mode.actionJs) +
                '()">' +
                I18n.t(mode.actionKey) +
                '</button>';
        }
        html += '</div>';
    }
    return html;
}

/* A stored switch, read in whichever grammar wrote it.

   Two spellings are on disk and always have been: `renderParamCheckbox` stored the TEXTS
   'true'/'false' until it started storing `this.checked`, every other checkbox stored the
   boolean, and a hand-written or exported workflow file holds either. `p.x ? 'checked' : ''`
   reads the text 'false' as ON — the box then shows the opposite of what the run does, which
   is the one thing a settings panel may not do. Same rule as the backend's
   `utils.helpers.as_bool`: a value that states nothing (absent, blank, a word neither list
   knows) answers the default the panel shows. */
function boolParam(value, defVal) {
    if (value === undefined || value === null) return !!defVal;
    if (typeof value === 'boolean') return value;
    if (typeof value === 'number') return value === value && value !== 0;
    var text = String(value).trim().toLowerCase();
    if (['true', '1', 'yes', 'y', 'on', '是'].indexOf(text) >= 0) return true;
    if (['false', '0', 'no', 'n', 'off', 'none', 'null', 'nan', '否', '不', '假'].indexOf(text) >= 0) return false;
    return !!defVal;
}

/* One select's options, with the node's own stored value kept on screen when it is not one
   of the choices. Painting the first option instead would show a choice the run then
   refuses BY NAME (the backend refuses an unoffered `select` rather than guessing), so the
   user would re-pick exactly what was already written and still be refused. The extra
   option carries the raw text through escapeHtml: it is the user's own data, most often
   from a file they edited by hand. */
function selectOptionTags(items, stored, defVal) {
    var value =
        stored === undefined || stored === null || String(stored).trim() === ''
            ? String(defVal === undefined ? '' : defVal)
            : String(stored);
    var known = items.some(function (item) {
        return String(item.value) === value;
    });
    var html = items
        .map(function (item) {
            /* ``disabled`` is the one thing a select cannot do with styling: an option the machine
               cannot honour is still a value the element can be asked for (keyboard, a stale draft,
               an autofill). A node restored onto a Linux server keeps its stored mode and shows it
               here as a selected-but-disabled row — the panel says what the canvas already knows,
               and ``sourceNodeErrors`` refuses the run rather than starting it. */
            return (
                '<option value="' +
                escapeHtml(String(item.value)) +
                '"' +
                (known && String(item.value) === value ? ' selected' : '') +
                (item.disabled ? ' disabled' : '') +
                '>' +
                escapeHtml(String(item.label)) +
                '</option>'
            );
        })
        .join('');
    if (known || value === '') return html;
    return (
        html +
        '<option value="' +
        escapeHtml(value) +
        '" selected>' +
        escapeHtml(I18n.t('settings.unknownOption').replace('{value}', value)) +
        '</option>'
    );
}

function sourceSelectHtml(nodeId, labelKey, options, value, onChange) {
    if (!onChange) return '';
    var html =
        '<div class="settings-group"><label class="settings-label">' +
        I18n.t(labelKey) +
        '</label><select class="settings-select" onchange="' +
        onChange +
        '">';
    html += selectOptionTags(
        options.map(function (o) {
            // A real catalogue key is translated; an empty one (a user-typed account name)
            // shows the value as typed — a name they chose is not the program's word to look up.
            // ``labelSuffix`` is for a reason the option needs to carry itself (a machine
            // requirement this host does not meet), already in the canvas's language.
            return {
                value: o.value,
                label: (o.labelKey ? I18n.t(o.labelKey) : o.value) + (o.labelSuffix || ''),
                disabled: !!o.disabled,
            };
        }),
        value,
        ''
    );
    return html + '</select></div>';
}

function sourceFieldHtml(nodeId, f, value, allParams) {
    if (!ID_SHAPE.test(String(f.key))) return '';
    var v = value === undefined || value === null || value === '' ? f.default : value;
    var hint = sourceFieldHint(f);
    var tail = hint ? '<div style="font-size:11px;color:var(--text-dim);">' + hint + '</div>' : '';
    if (f.control === 'checkbox') {
        /* The label wraps the box on purpose: a 12px caption beside a checkbox is
           a click target, and the panel's other toggles already work that way. */
        return (
            '<div class="settings-group"><label style="display:flex;gap:6px;align-items:center;font-size:12px;cursor:pointer;">' +
            '<input type="checkbox" ' +
            (boolParam(v, f.default) ? 'checked' : '') +
            ' onchange="' +
            paramCall(nodeId, f.key, 'this.checked') +
            '">' +
            I18n.t(f.labelKey) +
            '</label>' +
            tail +
            '</div>'
        );
    }
    var label = '<label class="settings-label">' + I18n.t(f.labelKey) + '</label>';
    var input;
    if (f.control === 'textarea') {
        /* A field whose list can be fed from an upstream column shows itself disabled
           the moment the user names one: the executor crawls the table, not this box,
           and grey says so before the run rather than after. Which fields can be fed
           is the matrix's answer (f.fedBy), never a list the panel keeps by hand. */
        var fedAway = f.fedBy && allParams && String(allParams[f.fedBy] || '').trim();
        input =
            '<textarea class="settings-input" rows="5" placeholder="' +
            escapeHtml(f.placeholder || '') +
            '" onchange="' +
            paramCall(nodeId, f.key, 'this.value') +
            '"' +
            (fedAway ? ' disabled' : '') +
            '>' +
            escapeHtml(v) +
            '</textarea>';
    } else if (f.control === 'number') {
        input =
            '<input class="settings-input" type="number"' +
            (f.minimum != null ? ' min="' + parseInt(f.minimum, 10) + '"' : '') +
            (f.maximum != null ? ' max="' + parseInt(f.maximum, 10) + '"' : '') +
            ' value="' +
            escapeHtml(v) +
            '" onchange="' +
            numberCall(nodeId, f.key, f.default) +
            '">';
    } else if (f.control === 'select') {
        var isBackend = f.key === 'backend';
        var html = sourceSelectHtml(
            nodeId,
            f.labelKey,
            f.options.map(function (o) {
                if (!isBackend) return { value: o.value, labelKey: o.labelKey };
                /* Which tool this cell can actually run is the server's answer, not a rule here. */
                var ok = Capabilities.backendState(allParams.platform, allParams.collect || allParams.mode, o.value);
                return {
                    value: o.value,
                    labelKey: o.labelKey,
                    disabled: !ok.runnable,
                    labelSuffix: ok.runnable ? '' : '（' + I18n.t(ok.wordKey) + '）',
                };
            }),
            String(v),
            paramCall(nodeId, f.key, 'this.value') + (isBackend ? reopenCall(nodeId) : '')
        );
        return hint ? html + '<div class="settings-group">' + tail + '</div>' : html;
    } else {
        input =
            '<input class="settings-input" value="' +
            escapeHtml(v) +
            '" placeholder="' +
            escapeHtml(f.placeholder || '') +
            '" onchange="' +
            paramCall(nodeId, f.key, 'this.value') +
            '">';
    }
    return '<div class="settings-group">' + label + input + tail + '</div>';
}

function sourceFieldHint(f) {
    if (f.hintKey) return I18n.t(f.hintKey);
    if (f.linksOf) {
        /* The selected platform decides what a usable link looks like, so the
           panel names it instead of listing every site's URL shape at once. */
        return I18n.t('settings.commentUrlsHintPlat').replace('{plat}', I18n.t('platform.' + f.linksOf));
    }
    return '';
}


/* Settings Panel */
/* Tokenisation fields shared by the 处理 operation and a legacy 分词 node.
   A chart reads word/frequency pairs, so wiring a visualize downstream forces the
   word-frequency shape; that is a DISPLAY default written without saveState. */
function renderTokenizeExtra(nodeId, node, p) {
    var hasDownstreamVisualize = canvas.connections.some(function (c) {
        return c.from === nodeId && canvas.nodes[c.to] && canvas.nodes[c.to].type === 'visualize';
    });
    if (hasDownstreamVisualize && p.output_mode !== 'word_freq') {
        p.output_mode = 'word_freq';
    }
    var html = '<div class="settings-group"><label class="settings-label">' + I18n.t('settings.outputMode') + '</label>' +
        (hasDownstreamVisualize
            ? '<div style="font-size:12px;color:var(--accent);padding:4px 0;">' + I18n.t('settings.tokenizeOutputLocked') + '</div>'
            : '<select class="settings-select" onchange="updateParam(\'' + nodeId + '\',\'output_mode\',this.value)">' +
              selectOptionTags(
                  ['word_freq', 'words_only', 'csv_line'].map(function (m) {
                      return { value: m, label: I18n.t('outputMode.' + m) };
                  }),
                  p.output_mode,
                  'word_freq'
              ) +
              '</select>') + '</div>';
    if ((p.output_mode || 'word_freq') === 'word_freq') {
        html += '<div class="settings-group"><label class="settings-label">' + I18n.t('settings.topN') + '</label>' +
            '<input class="settings-input" type="number" value="' + escapeHtml(p.top_n || '') + '" placeholder="' +
            I18n.t('settings.topNPlaceholder') + '" onchange="updateParam(\'' + nodeId + '\',\'top_n\',this.value)"></div>';
    }
    return html;
}

/* ── The lineage line: what this node will emit ─────────────────────────────
   The answer is the server's (`/api/workflow/diagnostics`), which is why the panel
   cannot render it from node params alone: an Upload node's columns are the stored
   dataset's, and they become knowable only after the server has the file. Both the
   panel build and a later `Diagnostics` refresh must word it through ONE function,
   or a repaint would say it differently from the first render. */
var OUTPUT_COLUMN_NODE_TYPES = ['source', 'upload', 'process', 'analysis', 'biblio', 'fuse', 'accumulate', 'tokenize', 'resume', 'comment'];

function outputColumnsHtml(nodeId) {
    var text = outputColumnsText(nodeId);
    return text === null
        ? ''
        : '<div id="settings-output-cols" class="settings-group node-output-cols" style="font-size:11px;color:var(--text-dim);">' +
          text + '</div>';
}

/* ── The node's own problems, with a one-click fix where the server names one ──
   `Diagnostics._validation.entries` is the run gate's own answer (id/code/message/param/fix), so
   this panel and the console cannot disagree about what is wrong. A fix is a mechanical edit of
   top-level parameters the declaration itself provides (a removed chart type back to the manifest
   default, a save node's format to the one its parents can produce) — never a guessed column. */
function validationEntriesFor(nodeId) {
    var validation = typeof Diagnostics !== 'undefined' ? Diagnostics._validation : null;
    var entries = (validation && validation.entries) || [];
    var mine = [];
    for (var i = 0; i < entries.length; i += 1) {
        if (String(entries[i].id) === String(nodeId)) mine.push(entries[i]);
    }
    return mine;
}

function validationProblemsHtml(nodeId) {
    var entries = validationEntriesFor(nodeId);
    if (!entries.length) return '';
    var html = '<div class="settings-group settings-problems">';
    for (var i = 0; i < entries.length; i += 1) {
        var entry = entries[i];
        html += '<div class="settings-problem" style="font-size:11px;color:#d9705a;padding:2px 0;">' +
            escapeHtml(entry.message);
        if (entry.fix && entry.fix.set) {
            html += ' <button class="menu-btn" onclick="applyValidationFix(\'' + attrJsArg(nodeId) + '\',' + i + ')">' +
                escapeHtml(I18n.t('btn.applyFix')) + '</button>';
        }
        html += '</div>';
    }
    return html + '</div>';
}

function applyValidationFix(nodeId, index) {
    var entry = validationEntriesFor(nodeId)[index];
    if (!entry || !entry.fix || !entry.fix.set) return;
    var changes = entry.fix.set;
    Object.keys(changes).forEach(function (param) {
        updateParam(nodeId, param, changes[param]);
    });
    /* Repaint now, then ask the server again: the gate's next answer clears the badge (or names
       the next problem) without waiting for an unrelated edit to arm the debounce. */
    if (canvas._settingsNodeId === nodeId) openSettings(nodeId);
    if (typeof Diagnostics !== 'undefined' && Diagnostics.refresh) Diagnostics.refresh();
}

function outputColumnsText(nodeId) {
    var node = canvas.nodes[nodeId];
    if (!node || OUTPUT_COLUMN_NODE_TYPES.indexOf(node.type) < 0 || typeof Diagnostics === 'undefined') return null;
    var cols = Diagnostics.outputColumns(nodeId);
    if (cols === null) return I18n.t('diagnostics.unknownCols');
    return cols.length
        ? I18n.t('diagnostics.outputCols') + ': ' + escapeHtml(cols.join(', '))
        : I18n.t('diagnostics.outputColsNone');
}

/* Repaint ONLY that line when diagnostics answer after the panel was rendered.
   Rebuilding the whole form here would discard whatever the user is typing in —
   `openSettings` is a deliberate rebuild after an edit, a background refresh is not. */
function paintOutputColumns(nodeId) {
    var el = document.getElementById('settings-output-cols');
    if (!el) return;
    var text = outputColumnsText(nodeId);
    if (text !== null) el.innerHTML = text;
}

/* The canvas draft is already part of the AI context (``workflow-active.js`` reports it), so this
   entry only has to name WHICH node the question is about. The question is prefilled, not sent:
   the panel opens on a new chat with the composer focused and the user decides what to ask. */
function askAINode(nodeId) {
    var node = canvas.nodes[nodeId];
    if (!node) return;
    var title = node.title || I18n.t('node.' + node.type);
    window.CixiAiPanel?.askAbout({ prompt: I18n.t('ai.askNodePrompt', { title: title, id: nodeId }) });
}

/* ── Settings renderers: the manifest picks the form ──────────────────────────
   A node's form is a fact of its capability, not of this shell. The manifest declares ``ui.form``
   (``schema`` or ``custom``) and, for a custom form, ``ui.custom_renderer``; the module that owns
   that form registers it here and ``openSettings`` dispatches. A new node type is a manifest plus
   one registration — never an ``if`` in this function.
   A manifest naming a renderer nobody registered, or a page whose catalogue did not load, is a
   NAMED refusal in the panel: an empty form would read as "this node has no options". */
var SETTINGS_RENDERERS = {};
function registerSettingsRenderer(id, renderer) {
    SETTINGS_RENDERERS[id] = renderer;
}

var SCHEMA_SETTINGS_RENDERER = { html: renderSchemaSettings };

function settingsRenderer(type) {
    /* `reusable` is a canvas-owned type, not a capability: its form comes from a template snapshot,
       so it registers under its own type name instead of a manifest renderer id. */
    if (type === 'reusable') return SETTINGS_RENDERERS.reusable || null;
    var ui = (typeof NodeTypes !== 'undefined' && NodeTypes.ready()) ? NodeTypes.ui(type) : null;
    if (!ui) return null;
    if (ui.form === 'schema') return SCHEMA_SETTINGS_RENDERER;
    return SETTINGS_RENDERERS[ui.customRenderer] || null;
}

function settingsRendererRefusal(type) {
    var ready = typeof NodeTypes !== 'undefined' && NodeTypes.ready();
    var ui = ready ? NodeTypes.ui(type) : null;
    var reason;
    if (!ready) reason = I18n.t('settings.noCatalogue');
    else if (!ui) reason = I18n.t('settings.unknownType', { type: type });
    else reason = I18n.t('settings.noRenderer', { renderer: ui.customRenderer || type, type: type });
    return '<div class="settings-group settings-renderer-refusal">' + escapeHtml(reason) + '</div>';
}

/* The generic form: one control per declared parameter, in manifest order. It renders what the
   catalogue serves and nothing else — a parameter added to a manifest appears here with no JS edit.
   A label the manifest did not declare falls back to the raw parameter name (never a guessed
   sentence); the completeness gate refuses that for every schema-form capability. */
function renderSchemaSettings(nodeId, node) {
    var ready = typeof NodeTypes !== 'undefined' && NodeTypes.ready();
    var specs = ready ? NodeTypes.params(node.type) : [];
    var ui = ready ? NodeTypes.ui(node.type) : null;
    var p = node.params || {};
    var html = '';
    if (ui && ui.hintKey) {
        html += '<div class="settings-group" style="font-size:11px;color:var(--text-dim);">' +
            escapeHtml(I18n.t(ui.hintKey)) + '</div>';
    }
    for (var i = 0; i < specs.length; i += 1) {
        html += renderSchemaParam(nodeId, p, specs[i]);
    }
    return html;
}

function renderSchemaParam(nodeId, p, spec) {
    var value = p[spec.name] !== undefined ? p[spec.name] : spec.default;
    var label = escapeHtml(I18n.t(spec.labelKey || spec.name));
    var placeholder = spec.placeholderKey ? I18n.t(spec.placeholderKey) : spec.placeholder || '';
    var widget = spec.widget || 'text';
    var hint = spec.descriptionKey
        ? '<div class="settings-hint">' + escapeHtml(I18n.t(spec.descriptionKey)) + '</div>'
        : '';
    if (widget === 'switch') {
        return '<div class="settings-group"><label class="settings-label">' +
            '<input type="checkbox" ' + (boolParam(value, spec.default === true) ? 'checked' : '') + ' ' +
            'onchange="' + paramCall(nodeId, spec.name, 'this.checked') + '"> ' + label + '</label>' + hint +
            '</div>';
    }
    var input;
    if (widget === 'select') {
        input = '<select class="settings-select" onchange="' + paramCall(nodeId, spec.name, 'this.value') + '">' +
            selectOptionTags(
                (spec.enum || []).map(function (option) {
                    return { value: option, label: option };
                }),
                value,
                spec.default
            ) +
            '</select>';
    } else if (widget === 'textarea' || widget === 'json') {
        input = '<textarea class="settings-input" rows="4" placeholder="' + escapeHtml(placeholder) + '" ' +
            'onchange="' + paramCall(nodeId, spec.name, 'this.value') + '">' +
            escapeHtml(value === null || value === undefined ? '' : value) + '</textarea>';
    } else {
        input = '<input class="settings-input" type="' + (widget === 'number' ? 'number' : 'text') + '" ' +
            'value="' + escapeHtml(value === null || value === undefined ? '' : value) + '" ' +
            'placeholder="' + escapeHtml(placeholder) + '" ' +
            'onchange="' + paramCall(nodeId, spec.name, 'this.value') + '">';
    }
    return '<div class="settings-group"><label class="settings-label">' + label + '</label>' + input + hint + '</div>';
}

function openSettings(nodeId) {
    var node = canvas.nodes[nodeId];
    if (!node) {
        /* Stale id (the node was deleted while the panel was open, or a redo
           dropped it): never leave an orphan panel on screen. */
        canvas.closeSettingsIfStale();
        return;
    }
    var previousNode = canvas._settingsNodeId;
    var wasOpen = !!previousNode;
    /* Rebuilding the SAME open panel (every parameter edit lands here) must keep its offset —
       the caret may be near the bottom. Opening a DIFFERENT node starts at the top. */
    var sameNode = previousNode === nodeId;
    canvas._settingsNodeId = nodeId;
    /* Focus moves into the panel only on a CLOSED→OPEN transition. openSettings is also the
       rebuild path after every parameter edit, and stealing focus there would drop the caret out
       of the field the user is typing in. Remember the opener so closeSettings can hand focus
       back to it (keyboard users are not dumped to the top of the page). */
    if (!wasOpen) {
        canvas._settingsReturnFocus = document.activeElement;
    }
    var panel = document.getElementById('node-settings');
    var content = document.getElementById('settings-content');
    panel.classList.add('open');
    var html = '<div class="settings-group">' +
        '<label class="settings-label">' + I18n.t('settings.nodeType') + '</label>' +
        '<span style="font-size:12px;color:var(--text-dim);">' + escapeHtml(nodeTypeWord(node.type)) + '</span>' +
        '</div>' +
        '<div class="settings-group"><button class="menu-btn" onclick="askAINode(\'' + attrJsArg(nodeId) + '\')">' +
        escapeHtml(I18n.t('ai.askNode')) + '</button></div>';
    /* The columns this node will emit — the edit-time lineage. A producer whose shape
       the server can see lists them; a crawl/comment/resume says so plainly rather than
       guessing. `outputColumnsHtml` is shared with the in-place repaint below. */
    html += outputColumnsHtml(nodeId);
    /* What the server's validation says about THIS node, with a button where the repair is
       mechanical. The badge title carries the same sentences; the panel is where a fix can be
       applied without hunting for the box it names. */
    html += validationProblemsHtml(nodeId);
    var renderer = settingsRenderer(node.type);
    if (renderer) html += renderer.html(nodeId, node);
    else html += settingsRendererRefusal(node.type);
    content.innerHTML = html; if (typeof refreshSplitLive === 'function') refreshSplitLive();
    if (!sameNode) {
        /* Opening for a DIFFERENT node starts at the top. The panel is the scroll container, and
           it used to keep the previous form's offset: open a long node, scroll to its bottom,
           then open a short one and the panel shows blank space below the content until you
           scroll up yourself. A rebuild of the SAME open panel (every parameter edit) keeps its
           offset — the caret may be down there. */
        panel.scrollTop = 0;
        content.scrollTop = 0;
        /* The resize grip is pinned by cancelling the panel's scroll; after a reset the cancelling
           transform has to follow the new offset or the grip lands somewhere else for a frame. */
        var grip = panel.querySelector('.resize-handle');
        if (grip) grip.style.transform = 'translate(0px,0px)';
    }
    if (renderer && typeof renderer.mounted === 'function') renderer.mounted(nodeId, node);
    canvas.updateSettingsButton();
    if (!wasOpen) _focusFirstSetting();
}

function renderSourceSettings(nodeId, node) {
    var html = '';
    /* The form is the matrix: which platforms exist, which of them want
           links instead of a keyword, and every field in between come from
           /api/capabilities (see Capabilities above), so the panel and the
           executor cannot disagree about what a platform offers. */
        html += sourcePanelHtml(nodeId, node.params);
        /* Only a mode whose walk is newest-first and has a stable item identity can
           stop at the previous completed run's boundary. Today that is Bilibili's
           author uploads (BV号); the backend refuses the switch everywhere else. */
        var wmPlatform = node.params.platform || node.platform || '';
        var wmMode = (typeof Capabilities !== 'undefined' && Capabilities.ready())
            ? Capabilities.mode(wmPlatform, node.params.collect || node.params.mode)
            : null;
        if (wmPlatform === 'bilibili' && wmMode && wmMode.handler === 'author') {
            html += '<div class="settings-group"><label class="settings-label">' +
                '<input type="checkbox" ' + (boolParam(node.params.watermark, false) ? 'checked' : '') + ' ' +
                'onchange="updateParam(\'' + nodeId + '\',\'watermark\',this.checked)"> ' +
                I18n.t('settings.watermark') + '</label>' +
                '<div class="settings-hint">' + I18n.t('settings.watermarkHint') + '</div></div>';
        }
    return html;
}

function renderCommentSettings(nodeId, node) {
    var html = '';
    /* Source-like crawler: article links go in, comment rows come out. The
           panel mirrors the WeChat source block (a multi-line textarea) and the
           recrawl checkbox markup, because zhihu comment pages refuse headless
           sessions — so the hint has to warn that a visible window opens. */
        var p = node.params;
        /* The legacy standalone Comment node (kept for older canvases) has no
           platform selector — each link is dispatched by its own domain, so
           the hint says the mix is deliberate, not an oversight. */
        html += '<div class="settings-group"><label class="settings-label">' + I18n.t('settings.commentUrls') + '</label>' +
            '<textarea class="settings-input" rows="5" placeholder="https://www.zhihu.com/question/... &#10;https://weibo.com/... &#10;https://www.xiaohongshu.com/explore/..." ' +
            'onchange="updateParam(\'' + nodeId + '\',\'urls\',this.value)">' + escapeHtml(p.urls || '') + '</textarea>' +
            '<div style="font-size:11px;color:var(--text-dim);">' + I18n.t('settings.commentUrlsHintMixed') + '</div></div>' +
            '<div class="settings-group"><label class="settings-label">' + I18n.t('settings.commentLimit') + '</label>' +
            '<input class="settings-input" type="number" min="0" value="' + escapeHtml(p.comment_limit != null ? p.comment_limit : 0) + '" ' +
            'onchange="updateParam(\'' + nodeId + '\',\'comment_limit\',parseInt(this.value)||0)">' +
            '<div style="font-size:11px;color:var(--text-dim);">' + I18n.t('settings.commentLimitHint') + '</div></div>' +
            /* A table-side time filter over the comments already crawled — distinct from a
               crawl node's start/end (which bound how far back to CRAWL). Keys are
               comment_start/comment_end so the two never share a name. Both ends or neither:
               a half range is refused by the backend, not guessed. */
            '<div class="settings-group"><label class="settings-label">' + I18n.t('settings.commentStart') + '</label>' +
            '<input class="settings-input" value="' + escapeHtml(p.comment_start || '') + '" placeholder="2026-01-01" ' +
            'onchange="updateParam(\'' + nodeId + '\',\'comment_start\',this.value)"></div>' +
            '<div class="settings-group"><label class="settings-label">' + I18n.t('settings.commentEnd') + '</label>' +
            '<input class="settings-input" value="' + escapeHtml(p.comment_end || '') + '" placeholder="2026-12-31" ' +
            'onchange="updateParam(\'' + nodeId + '\',\'comment_end\',this.value)">' +
            '<div style="font-size:11px;color:var(--text-dim);">' + I18n.t('settings.commentTimeHint') + '</div></div>' +
            '<div class="settings-group"><label class="settings-label">' + I18n.t('settings.partSize') + '</label>' +
            '<input class="settings-input" type="number" min="0" value="' + escapeHtml(p.part_size != null ? p.part_size : 50) + '" ' +
            'onchange="updateParam(\'' + nodeId + '\',\'part_size\',parseInt(this.value)||0)">' +
            '<div style="font-size:11px;color:var(--text-dim);">' + I18n.t('settings.partSizeHint') + '</div></div>' +
            '<div class="settings-group"><label class="settings-label">' + I18n.t('settings.format') + '</label>' +
            '<select class="settings-select" onchange="updateParam(\'' + nodeId + '\',\'format\',this.value)">' +
            selectOptionTags(
                ['csv', 'json'].map(function (f) {
                    return { value: f, label: I18n.t('format.' + f) };
                }),
                p.format,
                'csv'
            ) +
            '</select></div>' +
            '<div class="settings-group"><label style="display:flex;gap:6px;align-items:center;font-size:12px;cursor:pointer;">' +
            '<input type="checkbox" ' + (boolParam(p.per_article_file, false) ? 'checked' : '') + ' ' +
            'onchange="updateParam(\'' + nodeId + '\',\'per_article_file\',this.checked)">' + I18n.t('settings.perArticleFile') + '</label></div>' +
            '<div class="settings-group"><label style="display:flex;gap:6px;align-items:center;font-size:12px;cursor:pointer;">' +
            '<input type="checkbox" ' + (boolParam(p.keep_parts, true) ? 'checked' : '') + ' ' +
            'onchange="updateParam(\'' + nodeId + '\',\'keep_parts\',this.checked)">' + I18n.t('settings.keepParts') + '</label></div>' +
            /* 重新采集 belongs here for the same reason it exists on a source node: the comment
               walk shares that walk's ledger, so a comment already stored is skipped rather than
               re-fetched — and a node whose form cannot say "collect again" leaves the user with
               an empty table and no explanation. (Measured: it was missing on every platform's
               comment node, which is what the matrix test now refuses.) */
            '<div class="settings-group"><label style="display:flex;gap:6px;align-items:center;font-size:12px;cursor:pointer;">' +
            '<input type="checkbox" ' + (boolParam(p.recrawl, false) ? 'checked' : '') + ' ' +
            'onchange="updateParam(\'' + nodeId + '\',\'recrawl\',this.checked)">' + I18n.t('settings.recrawl') + '</label>' +
            '<div class="settings-hint">' + I18n.t('settings.recrawlHint') + '</div></div>' +
            '<div class="settings-group" style="font-size:11px;color:var(--text-dim);">' + I18n.t('settings.commentHint') + '</div>';
    return html;
}

function renderUploadSettings(nodeId, node) {
    var html = '';
    /* The single place a file enters a workflow: pick a CSV / JSON / TXT
           and this node publishes its rows to whatever is connected below. */
        var p = node.params;
        /* Two buttons and a status word share one row; a narrow panel has to wrap them instead
           of pushing the status out of the frame (measured on a 300 px panel: 已加载 was cut). */
        html += '<div class="settings-group upload-actions">' +
            '<button class="menu-btn" onclick="dataNodes.pickFile(\'' + nodeId + '\')">' + I18n.t('btn.uploadFile') + '</button>' +
            /* Asked where this file comes from at the moment the user is holding the picker,
               not from a menu he has to remember existed. */
            '<button class="menu-btn" onclick="toggleSourceHelp()">' + I18n.t('sourceHelp.button') + '</button>' +
            '<span class="upload-status">' +
            (p.dataset_id ? I18n.t('dataSource.loaded') + ': ' + escapeHtml(p.dataset_name || p.dataset_id) : I18n.t('dataSource.none')) +
            '</span></div>';
        if (node._datasetMissing) {
            /* The file this node pointed at is gone from the library, so its id was
               cleared to keep a run off a dead pointer — say what happened, not just
               "no file". */
            html += '<div class="settings-group dataset-missing">' + I18n.t('dataSource.missingRef') + '</div>';
        }
        /* A file already in the dataset library (a prior upload, a paste, an analysis
           result) can be attached without re-uploading it: the executor only needs a
           valid dataset_id. The list is fetched and rendered after the panel opens
           (loadDatasetOptions), so it can be filtered and carry per-file metadata. */
        html += '<div class="settings-group"><label class="settings-label">' + I18n.t('settings.chooseDataset') + '</label>' +
            '<div class="dataset-picker">' +
            '<input class="settings-input" id="dataset-filter-' + nodeId + '" placeholder="' +
            escapeHtml(I18n.t('settings.datasetFilter')) + '" oninput="dataNodes.filterDatasets(\'' + nodeId + '\', this.value)">' +
            '<select class="settings-select" id="dataset-pick-' + nodeId + '" ' +
            'onchange="dataNodes.pickFromDataset(\'' + nodeId + '\', this.value)">' +
            '<option value="' + escapeHtml(p.dataset_id || '') + '" selected>' +
            escapeHtml(p.dataset_name || I18n.t('dataSource.chooseLoading')) + '</option></select>' +
            '</div>' +
            '<div id="dataset-hint-' + nodeId + '" class="dataset-hint" style="font-size:11px;color:var(--text-dim);"></div>' +
            '<div style="display:flex;gap:8px;margin-top:6px;">' +
            /* Only offered when there is a dataset to describe: with no file attached the old
               button was rendered anyway and its handler returned without a word, so it looked
               broken (the fused demo's upload node is exactly that state). */
            (p.dataset_id
                ? '<button class="menu-btn" onclick="dataNodes.toggleDatasetDetail(\'' + nodeId + '\')">' +
                  I18n.t('settings.datasetDetail') + '</button>'
                : '') +
            (p.dataset_id ? '<button class="menu-btn" onclick="dataNodes.applyToOtherUploadNodes(\'' + nodeId + '\')">' + I18n.t('settings.applyToOthers') + '</button>' : '') +
            '</div>' +
            '<div id="dataset-detail-' + nodeId + '" class="dataset-detail" style="display:none;"></div></div>';
        if (p.dataset_id && p.row_count) {
            html += '<div class="settings-group" style="font-size:11px;color:var(--text-dim);">' +
                p.row_count + ' ' + I18n.t('settings.rows') + '</div>';
        }
        if (p.dataset_id) {
            /* Worth saying out loud: this is the reason reopening the saved
               workflow does not ask for the file again. */
            html += '<div class="settings-group" style="font-size:11px;color:var(--text-dim);">' +
                I18n.t('dataSource.persisted') + '</div>';
        }
        html += '<div class="settings-group"><button class="menu-btn" onclick="dataNodes.previewData(\'' + nodeId + '\')">' +
            I18n.t('btn.previewData') + '</button></div>';
    return html;
}

function renderAccumulateSettings(nodeId, node) {
    var html = '';
    /* The node appends this run's rows to a named, versioned table and passes the
           full table downstream. Identity is an explicit choice: whole-row equality
           or named key columns; the backend refuses a missing key by name. */
        var p = node.params;
        html += renderParamInput(nodeId, p, 'lineage_name', 'settings.accumulateName', 'text', '');
        html += renderParamSelect(nodeId, p, 'identity', 'settings.accumulateIdentity', 'row', [
            { v: 'row', l: I18n.t('settings.accumulateRow') },
            { v: 'columns', l: I18n.t('settings.accumulateColumns') },
        ]);
        html += renderParamInput(nodeId, p, 'key_columns', 'settings.accumulateKeys', 'text', '');
        var lineageArg = attrJsArg(String(p.lineage_name || '').trim());
        if (lineageArg) {
            html += '<div class="settings-group upload-actions">' +
                '<button class="menu-btn" style="color:var(--err)" ' +
                'onclick="datasetManager.resetLineage(\'' + lineageArg + '\')">' +
                I18n.t('datasetMgr.lineageReset') + '</button></div>';
        }
        html += '<div class="settings-hint">' + I18n.t('settings.accumulateHint') + '</div>';
    return html;
}

function renderProcessSettings(nodeId, node) {
    var html = '';
    var p = node.params;
        var opSpec = null;
        var specs = (typeof NodeTypes !== 'undefined' && NodeTypes.ready()) ? NodeTypes.params('process') : [];
        for (var i = 0; i < specs.length; i++) {
            if (specs[i].name === 'operation') { opSpec = specs[i]; break; }
        }
        var PROCESS_OPS = (opSpec && opSpec.enum) || [];
        html += '<div class="settings-group"><label class="settings-label">' + I18n.t('settings.operation') + '</label>' +
            '<select class="settings-select" onchange="updateParam(\'' + nodeId + '\',\'operation\',this.value);openSettings(\'' + nodeId + '\')">' +
            selectOptionTags(
                PROCESS_OPS.map(function (op) {
                    return { value: op, label: I18n.t('op.' + op) };
                }),
                p.operation,
                'clean'
            ) +
            '</select></div>' +
            '<div class="settings-group"><label class="settings-label">' + I18n.t('settings.textColumn') + '</label>' +
            '<input class="settings-input" value="' + escapeHtml(p.text_column || '正文') + '" ' +
            'onchange="updateParam(\'' + nodeId + '\',\'text_column\',this.value)"></div>';

        if (p.operation === 'tokenize') html += renderTokenizeExtra(nodeId, node, p);

        /* Clean operation. Two ways to wash a table: the model reads each row and judges
           both artifacts and relevance; the rule set strips what a repost leaves behind
           (转发链, @提及, 话题标签, O网页链接, 展开c) for free. The topic box belongs to the model
           alone, and is therefore not shown for the rules that would ignore it. */
        if (p.operation === 'clean') {
            html += renderParamSelect(nodeId, p, 'mode', 'settings.mode', 'llm', [
                { v: 'llm', l: llmModeLabel() },
                { v: 'regex', l: I18n.t('mode.regex') },
            ]);
            if (p.mode === 'regex') {
                html += '<div class="settings-group"><div style="font-size:11px;color:var(--text-dim);">' +
                    I18n.t('settings.cleanRegexHint') + '</div></div>';
            } else {
                html += '<div class="settings-group"><label class="settings-label">' + I18n.t('settings.topic') + '</label>' +
                    '<input class="settings-input" value="' + escapeHtml(p.topic || '') + '" placeholder="e.g. topic" ' +
                    'onchange="updateParam(\'' + nodeId + '\',\'topic\',this.value)"></div>';
            }
        }

        /* Mode selector for emotion / tendency. The default is the fine-tuned BERT path (the
           recommended main model — see docs/why_finetuned_bert.md); a node that names no model runs
           the op's registered default, and the executor degrades to ml with a printed line when bert
           truly cannot run. Both also offer llm (row-by-row) and ml (offline sklearn). */
        if (p.operation === 'emotion' || p.operation === 'tendency') {
            var modeOptions = [
                { value: 'bert', label: I18n.t('mode.bert') },
                { value: 'llm', label: llmModeLabel() },
                { value: 'ml', label: I18n.t('mode.ml') },
            ];
            html += '<div class="settings-group"><label class="settings-label">' + I18n.t('settings.mode') + '</label>' +
                '<select class="settings-select" onchange="updateParam(\'' + nodeId + '\',\'mode\',this.value)">' +
                selectOptionTags(modeOptions, p.mode, 'bert') +
                '</select></div>';
            if (p.mode === 'ml') {
                html += '<div class="settings-group"><button class="menu-btn" onclick="trainMLModel(\'' + nodeId + '\')">' + I18n.t('settings.trainModel') + '</button></div>';
            }
            if (p.mode === 'bert') {
                html += renderBertField(nodeId, p);
            }
        }

        /* Sentiment polarity. Four ways to answer 正面/负面/中性. The default is the fine-tuned BERT
           path (the recommended main model): a node that names no model runs the op's registered
           default, and the executor degrades to SnowNLP with a printed line when bert truly cannot
           run. The thresholds only mean anything to the two modes that answer with a POLARITY
           PROBABILITY — ml and llm answer with a label they were trained or prompted to pick, and
           re-deciding it from their confidence number would be a second opinion about the model's
           own answer (see analyzers/sentiment.py). */
        if (p.operation === 'sentiment') {
            html += renderParamSelect(nodeId, p, 'mode', 'settings.mode', 'bert', [
                { v: 'bert', l: I18n.t('mode.bert') },
                { v: 'snownlp', l: I18n.t('mode.snownlp') },
                { v: 'ml', l: I18n.t('mode.ml') },
                { v: 'llm', l: llmModeLabel() },
            ]);
            if (p.mode === 'snownlp') {
                html += renderParamInput(nodeId, p, 'pos_threshold', 'settings.posThreshold', 'number', 0.6);
                html += renderParamInput(nodeId, p, 'neg_threshold', 'settings.negThreshold', 'number', 0.4);
                html += '<div class="settings-group"><div style="font-size:11px;color:var(--text-dim);">' +
                    I18n.t('settings.sentimentThresholdHint') + '</div></div>';
            }
            if (p.mode === 'bert') {
                html += renderBertField(nodeId, p);
            }
            if (p.mode === 'ml') {
                html += '<div class="settings-group"><button class="menu-btn" onclick="trainMLModel(\'' + nodeId + '\')">' + I18n.t('settings.trainModel') + '</button></div>';
            }
        }

        /* Keyword extraction. Three methods, and the third is the one for social text:
           jieba's built-in IDF table comes from a news corpus, so Weibo colloquial words
           score wrongly; tfidf_corpus fits the IDF on the user's own table instead. The
           word-class filter is what keeps 转发/哈哈 out of the list. */
        if (p.operation === 'keyword') {
            html += renderParamSelect(nodeId, p, 'method', 'settings.method', 'tfidf',
                [{ v: 'tfidf', l: 'TF-IDF' }, { v: 'textrank', l: 'TextRank' },
                 { v: 'tfidf_corpus', l: I18n.t('settings.methodCorpusIdf') }]);
            html += renderParamInput(nodeId, p, 'topk', 'settings.topk', 'number', 10);
            html += renderParamInput(nodeId, p, 'allow_pos', 'settings.allowPos', 'text', '');
            html += '<div class="settings-group"><div style="font-size:11px;color:var(--text-dim);">' +
                I18n.t('settings.allowPosHint') + '</div></div>';
            html += renderParamCheckbox(nodeId, p, 'merge', 'settings.merge', true);
        }

        /* Text clustering */
        if (p.operation === 'cluster') {
            html += renderParamSelect(nodeId, p, 'cluster_method', 'settings.clusterMethod', 'kmeans',
                [{ v: 'kmeans', l: 'K-Means' }, { v: 'kmeans++', l: 'K-Means++' }, { v: 'dbscan', l: 'DBSCAN' }]);
            html += renderParamInput(nodeId, p, 'n_clusters', 'settings.nClusters', 'number', 3);
            html += renderParamInput(nodeId, p, 'eps', 'settings.eps', 'number', 0.5);
            html += renderParamInput(nodeId, p, 'min_samples', 'settings.minSamples', 'number', 2);
        }

        /* Named entities. The rules need no model and stay the default; the
           model is for texts that name people and places without any of the
           surface cues the regexes look for. The category filter applies to
           both, so asking for persons only costs persons only. */
        if (p.operation === 'ner') {
            html += renderParamSelect(nodeId, p, 'mode', 'settings.mode', 'regex',
                [{ v: 'regex', l: I18n.t('mode.regex') }, { v: 'llm', l: llmModeLabel() },
                 { v: 'bert', l: I18n.t('mode.nerBert') }]);
            if (p.mode === 'bert') {
                html += renderParamInput(nodeId, p, 'bert_model', 'settings.bertModel', 'text', '');
            }
            html += '<div class="settings-group"><label class="settings-label">' + I18n.t('settings.entityTypes') +
                '</label><input class="settings-input" value="' + escapeHtml(p.entity_types || '') + '" placeholder="' +
                I18n.t('settings.entityTypesPlaceholder') + '" ' +
                'onchange="updateParam(\'' + nodeId + '\',\'entity_types\',this.value)">' +
                '<div style="font-size:11px;color:var(--text-dim);">' + I18n.t('settings.entityTypesHint') +
                '</div></div>';
        }

        /* Quantitative content analysis: deductive coding against a fixed codebook. */
        if (p.operation === 'content_analysis') {
            html += renderParamSelect(nodeId, p, 'mode', 'settings.analysisMode', 'code',
                [{ v: 'code', l: I18n.t('quant.modeCode') }, { v: 'dual', l: I18n.t('quant.modeDual') },
                 { v: 'report', l: I18n.t('quant.modeReport') }]);
            /* The text column is already rendered for every process node above — a second input
               here bound the same param twice and left one stale after an edit. The codebook hint
               is content-analysis specific: "open creates one" describes qualitative coding. */
            html += renderParamInput(nodeId, p, 'codebook_id', 'settings.quantCodebookId', 'text', '') +
                '<div class="settings-group"><div style="font-size:11px;color:var(--text-dim);">' +
                I18n.t('settings.quantCodebookHint') + '</div></div>';
        }

        /* Qualitative coding: the three grounded-theory passes. Every provider call is mirrored
           into a visible AI-workspace trace conversation by the shared LLM run context. */
        if (p.operation === 'qualitative_code') {
            html += renderParamSelect(nodeId, p, 'phase', 'settings.codingPhase', 'open',
                [{ v: 'open', l: I18n.t('coding.phaseOpen') }, { v: 'axial', l: I18n.t('coding.phaseAxial') },
                 { v: 'selective', l: I18n.t('coding.phaseSelective') }]);
            html += renderParamInput(nodeId, p, 'codebook_id', 'settings.codebookId', 'text', '') +
                renderParamInput(nodeId, p, 'codebook_name', 'settings.codebookName', 'text', '');
        }

        /* Zero-shot labelling: a temporary, user-named label set scored by a small NLI model. */
        if (p.operation === 'zero_shot') {
            html += renderParamInput(nodeId, p, 'labels', 'settings.zeroShotLabels', 'text', '') +
                renderParamInput(nodeId, p, 'model', 'settings.bertModel', 'text', 'MoritzLaurer/mDeBERTa-v3-base-mnli-xnli') +
                renderParamInput(nodeId, p, 'threshold', 'settings.zeroShotThreshold', 'number', 0);
        }

        /* Cyberbullying speech — the study's own object. The word-list path needs no model,
           costs nothing and gives the same answer twice; the model path is for the euphemisms
           a fixed list cannot see. */
        if (p.operation === 'aggression') {
            html += renderParamSelect(nodeId, p, 'mode', 'settings.mode', 'lexicon',
                [{ v: 'lexicon', l: I18n.t('mode.lexicon') }, { v: 'llm', l: llmModeLabel() }]);
            if (p.mode === 'llm') {
                html += renderParamInput(nodeId, p, 'model', 'settings.model', 'text', '');
            }
            html += '<div class="settings-group"><div style="font-size:11px;color:var(--text-dim);">' +
                I18n.t('settings.aggressionHint') + '</div></div>';
        }

        /* Bot / 水军 likelihood — per-author coordinated posting, a recall device (not a classifier). */
        if (p.operation === 'bot') {
            html += renderParamInput(nodeId, p, 'text_column', 'settings.textColumn', 'text', '正文');
            html += renderParamInput(nodeId, p, 'author_column', 'settings.botAuthorColumn', 'text', '评论者');
            html += renderParamInput(nodeId, p, 'time_column', 'settings.botTimeColumn', 'text', '评论时间');
            html += '<div class="settings-group"><div style="font-size:11px;color:var(--text-dim);">' +
                I18n.t('settings.botHint') + '</div></div>';
        }

        /* Anomaly detection */
        if (p.operation === 'anomaly') {
            html += renderParamInput(nodeId, p, 'columns', 'settings.columns', 'text', '');
            html += renderParamInput(nodeId, p, 'contamination', 'settings.contamination', 'number', 0.1);
        }

        /* Correlation analysis */
        if (p.operation === 'correlation') {
            html += renderParamInput(nodeId, p, 'columns', 'settings.columns', 'text', '');
            html += renderParamSelect(nodeId, p, 'corr_method', 'settings.corrMethod', 'pearson',
                [{ v: 'pearson', l: 'Pearson' }, { v: 'spearman', l: 'Spearman' }, { v: 'kendall', l: 'Kendall' }]);
            html += renderParamInput(nodeId, p, 'min_abs', 'settings.minAbs', 'number', 0.0);
        }

        /* Significance test: compare one numeric column across the levels of one group column.
           ttest/mannwhitney are two-group; anova/kruskal are two-or-more — the analyzer refuses a
           method whose group count it cannot serve, by name, so the panel offers all five and the
           server is the single authority (chisquare reads both columns as categories; mirrors PROCESS_ENUMS.sig_method). */
        if (p.operation === 'significance') {
            html += renderParamInput(nodeId, p, 'group_column', 'settings.groupColumn', 'text', '');
            html += renderParamInput(nodeId, p, 'value_column', 'settings.valueColumn', 'text', '');
            html += renderParamSelect(nodeId, p, 'sig_method', 'settings.sigMethod', 'ttest', [
                { v: 'ttest', l: "Welch's t" },
                { v: 'anova', l: 'ANOVA' },
                { v: 'mannwhitney', l: 'Mann-Whitney U' },
                { v: 'kruskal', l: 'Kruskal-Wallis H' }, { v: 'chisquare', l: I18n.t('settings.sigChiSquare') },
            ]);
        }

        /* AI 调用实时导出: the LLM ops rewrite a {stem}.live.{ext} snapshot
           after every settled batch — watch the enriched rows grow without
           waiting for the node (or the run) to finish. */
        var isLlmOp = nodeNeedsLlm(p, node.operation);
        if (isLlmOp) {
            /* Per-node model override: the transport (provider/host/key) stays
               run-global, but a node may pick its own local Ollama tag. Only
               offered on the ollama provider — an OpenRouter run cannot use a
               daemon tag it has no id for. The real tag list is filled in async
               by renderNodeModelSelect once the panel mounts; until then the box
               shows 跟随全局 plus whatever value is already stored. */
            if (typeof LLMSettings !== 'undefined' && LLMSettings.load().provider === 'ollama') {
                var modelOpts = [{ value: '', label: I18n.t('settings.followGlobalModel') }];
                if (p.model) modelOpts.push({ value: p.model, label: p.model });
                html += '<div class="settings-group"><label class="settings-label">' + I18n.t('settings.nodeModel') + '</label>' +
                    '<select class="settings-select" id="node-model-' + nodeId + '" ' +
                    'onchange="updateParam(\'' + nodeId + '\',\'model\',this.value)">' +
                    selectOptionTags(modelOpts, p.model, '') +
                    '</select></div>';
            }
            html += '<div class="settings-group"><label style="display:flex;gap:6px;align-items:center;font-size:12px;cursor:pointer;">' +
                '<input type="checkbox" ' + (boolParam(p.live_export, false) ? 'checked' : '') + ' ' +
                'onchange="updateParam(\'' + nodeId + '\',\'live_export\',this.checked)">' + I18n.t('settings.liveExport') + '</label>' +
                '<div style="font-size:11px;color:var(--text-dim);">' + I18n.t('settings.liveExportHint') + '</div></div>';
        }

    html += '<div class="settings-group"><button class="menu-btn" onclick="dataNodes.previewData(\'' + nodeId + '\')">' + I18n.t('btn.previewData') + '</button></div>';
    return html;
}

function renderTokenizeSettings(nodeId, node) {
    var html = '';
    /* A legacy 分词 node: new canvases create this as 处理 → 分词, but an old
           canvas keeps its own type and the same fields. */
        var p = node.params;
        html += '<div class="settings-group"><label class="settings-label">' + I18n.t('settings.textColumn') + '</label>' +
            '<input class="settings-input" value="' + escapeHtml(p.text_column || '') + '" placeholder="' + I18n.t('settings.textColumnPlaceholder') + '" ' +
            'onchange="updateParam(\'' + nodeId + '\',\'text_column\',this.value)"></div>' +
            renderTokenizeExtra(nodeId, node, p) +
            '<div class="settings-group"><button class="menu-btn" onclick="dataNodes.previewData(\'' + nodeId + '\')">' + I18n.t('btn.previewData') + '</button></div>';
    return html;
}

function renderResumeSettingsPanel(nodeId, node) {
    var html = '';
    /* Adopts rows a previous run already paid for. Both lists live on the
       server, so the panel fills them asynchronously below. */
    html += '<div class="settings-group" style="font-size:11px;color:var(--text-dim);">' + I18n.t('resume.hint') + '</div>' +
            '<div id="resume-pick" data-node="' + nodeId + '">' +
            '<div class="settings-group" style="font-size:11px;color:var(--text-dim);">…</div></div>' +
            '<div class="settings-group"><button class="menu-btn" onclick="renderResumeSettings(\'' + nodeId + '\')">' +
            I18n.t('resume.refresh') + '</button></div>';
    return html;
}

function renderOutputSettings(nodeId, node) {
    var html = '';
    var p = node.params;
        var pdfOnly = _outputIsPdfOnly(nodeId);
        /* An output fed only by a chart / compile has exactly one valid format; force it in the live
           model so the run sends pdf even if the select is never touched (the extension itself is
           enforced server-side). Filling a derived default on a mere OPEN is not a user edit, so this
           branch must not saveState() — that pushed an undo step and lit the dirty dot for looking. */
        if (pdfOnly && p.format !== 'pdf') {
            p.format = 'pdf';
        }
        var fmt = pdfOnly ? 'pdf' : (p.format || 'csv');
        html += '<div class="settings-group"><div style="font-size:11px;color:var(--text-dim);">' +
            I18n.t(pdfOnly ? 'settings.outputPdfHint' : 'settings.outputMergeHint') + '</div></div>';
        var formatOptions = pdfOnly
            ? [{ value: 'pdf', label: I18n.t('format.pdf') }]
            : ['csv', 'json', 'excel', 'txt', 'html', 'markdown', 'parquet'].map(function (f) {
                  return { value: f, label: I18n.t('format.' + f) };
              });
        html += '<div class="settings-group"><label class="settings-label">' + I18n.t('settings.format') + '</label>' +
            '<select class="settings-select" onchange="onOutputFormatChange(\'' + nodeId + '\',this.value)">' +
            selectOptionTags(formatOptions, p.format, pdfOnly ? 'pdf' : 'csv') +
            '</select></div>' +
            '<div class="settings-group"><label class="settings-label">' + I18n.t('settings.filename') + '</label>' +
            '<input class="settings-input" value="' + escapeHtml(p.filename || (pdfOnly ? 'export.pdf' : 'export.csv')) + '" ' +
            'onchange="updateParam(\'' + nodeId + '\',\'filename\',this.value)"></div>' +
            '<div class="settings-group"><label class="settings-checkbox-label">' +
            '<input type="checkbox" ' + (boolParam(p.filename_timestamp, false) ? 'checked' : '') + ' ' +
            'onchange="updateParam(\'' + nodeId + '\',\'filename_timestamp\',this.checked)"> ' +
            I18n.t('settings.filenameTimestamp') + '</label></div>';
        if (!pdfOnly && _upstreamDeclaresWindow(nodeId)) {
            html += '<div class="settings-group"><label class="settings-checkbox-label">' +
                '<input type="checkbox" ' + (boolParam(p.filename_time_range, false) ? 'checked' : '') + ' ' +
                'onchange="updateParam(\'' + nodeId + '\',\'filename_time_range\',this.checked)"> ' +
                I18n.t('settings.filenameTimeRange') + '</label></div>';
        }
        if (!pdfOnly && fmt === 'txt') {
            html += '<div class="settings-group"><label class="settings-label">' + I18n.t('settings.textColumn') + '</label>' +
                '<input class="settings-input" value="' + escapeHtml(p.text_column || '') + '" placeholder="optional: one column per line" ' +
                'onchange="updateParam(\'' + nodeId + '\',\'text_column\',this.value)"></div>';
        }
        if (!pdfOnly) {
            html += '<div class="settings-group"><button class="menu-btn" onclick="dataNodes.previewData(\'' + nodeId + '\')">' + I18n.t('btn.previewData') + '</button></div>';
        }
    return html;
}


/* Move the caret to the panel's first editable control when it is freshly opened, so a
   keyboard user who reaches a node lands inside its form rather than behind the canvas.
   Only ever called on a closed→open transition, so a rebuild during typing never fires it. */
function _focusFirstSetting() {
    var content = document.getElementById('settings-content');
    if (!content || !content.querySelector) return;
    var first = content.querySelector('input:not([type=hidden]), select, textarea, button');
    if (first && first.focus) first.focus();
}

/* ── Per-node Ollama model picker: fill the node's model select from the
   daemon's own tags ──
   The panel renders synchronously, so the box starts with just 跟随全局 + the
   stored value; this runs after mount and repopulates it with the real list.
   One fetch per session (the daemon list rarely changes while the page is
   open) — 刷新 in the AI panel stays the way to force a re-read. Guarded on the
   ollama provider by the caller. */
var _nodeOllamaModels = null; // cached tag list, or '' once a fetch failed
async function renderNodeModelSelect(nodeId) {
    var node = canvas.nodes[nodeId];
    if (!node) return;
    if (_nodeOllamaModels === null) {
        try {
            var resp = await fetch('/api/llm/ollama/models');
            var result = await resp.json();
            _nodeOllamaModels = (result.ok && result.models) || [];
        } catch (e) {
            _nodeOllamaModels = ''; // say it failed once, do not re-hit every panel open
        }
    }
    // A node captured before the await is not on the page after it: re-look the
    // select up (the panel may have been rebuilt while we were fetching).
    node = canvas.nodes[nodeId];
    var sel = document.getElementById('node-model-' + nodeId);
    if (!node || !sel) return;
    var current = node.params && node.params.model ? node.params.model : '';
    var tags = _nodeOllamaModels === '' ? [] : _nodeOllamaModels;
    var items = [{ value: '', label: I18n.t('settings.followGlobalModel') }];
    tags.forEach(function (m) {
        items.push({ value: m, label: m });
    });
    if (current && !tags.some(function (m) { return m === current; })) {
        items.push({ value: current, label: current });
    }
    sel.innerHTML = selectOptionTags(items, current, '');
}

/* ── Resume node: pick a stored run and one of its node outputs ── */
async function renderResumeSettings(nodeId) {
    var node = canvas.nodes[nodeId];
    if (!node) return;
    var p = node.params;
    var runs = [];
    try {
        var resp = await fetch('/api/runs/resumable', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ workflow: canvas.toWorkflowJSON(), all: true }),
        });
        var result = await resp.json();
        runs = (result.ok && result.runs) || [];
    } catch (e) {
        runs = [];
    }
    /* Looked up AFTER the await, and attributed to the node it belongs to.
       `openSettings` rewrites the whole form — which any parameter edit does — so the
       holder this call started with can be off the page when the answer lands, and the
       dropdown then never appears while everything looks idle. The guard used to run
       before the await, which is the one moment it could not be wrong. */
    /* Looked up AFTER the await, and attributed to the node it belongs to.
       `openSettings` rewrites the whole form — which any parameter edit does — so the
       holder this call started with can be off the page when the answer lands, and the
       dropdown then never appears while everything looks idle. The guard used to run
       before the await, which is the one moment it could not be wrong. */
    var holder = document.getElementById('resume-pick');
    if (!holder || holder.dataset.node !== nodeId) return;
    if (!runs.length) {
        holder.innerHTML = '<div class="settings-group" style="font-size:11px;color:var(--text-dim);">' + I18n.t('resume.none') + '</div>';
        return;
    }
    /* Whatever it was pointed at may have been purged since; falling back to
       the newest keeps the node usable instead of silently reading nothing. This is
       the panel filling its own default on a render, not the user choosing — so it
       writes the value (the dropdown and the run both read it) but must not saveState(),
       or merely opening the resume panel would push an undo step and mark the file dirty. */
    if (!runs.some(function (r) { return r.run_id === p.resume_run_id; })) {
        p.resume_run_id = runs[0].run_id;
    }
    var run = runs.filter(function (r) { return r.run_id === p.resume_run_id; })[0] || runs[0];
    var nodes = (run.nodes || []).filter(function (n) { return (n.row_count || 0) > 0; });
    if (!nodes.some(function (n) { return n.node_id === p.resume_node_id; })) {
        p.resume_node_id = '';
    }
    var html = '<div class="settings-group"><label class="settings-label">' + I18n.t('resume.runSelect') + '</label>' +
        '<select class="settings-select" onchange="updateParam(\'' + nodeId + '\',\'resume_run_id\',this.value);renderResumeSettings(\'' + nodeId + '\')">' +
        runs.map(function (r) {
            var label = (r.started_at || r.run_id) + ' · ' + (r.rows_kept || 0) + ' ' + I18n.t('settings.rows');
            return '<option value="' + escapeHtml(r.run_id) + '"' + (r.run_id === p.resume_run_id ? ' selected' : '') + '>' + escapeHtml(label) + '</option>';
        }).join('') +
        '</select></div>';
    html += '<div class="settings-group"><label class="settings-label">' + I18n.t('resume.nodeSelect') + '</label>' +
        '<select class="settings-select" onchange="updateParam(\'' + nodeId + '\',\'resume_node_id\',this.value);canvas.updateNodeDisplay(\'' + nodeId + '\')">' +
        '<option value=""' + (!p.resume_node_id ? ' selected' : '') + '>' + I18n.t('resume.autoNode') + '</option>' +
        nodes.map(function (n) {
            var label = (n.title || n.node_id) + ' · ' + n.row_count + ' ' + I18n.t('settings.rows');
            return '<option value="' + escapeHtml(n.node_id) + '"' + (n.node_id === p.resume_node_id ? ' selected' : '') + '>' + escapeHtml(label) + '</option>';
        }).join('') +
        '</select></div>';
    html += '<div class="settings-group"><label class="settings-label">' + I18n.t('resume.limit') + '</label>' +
        '<input class="settings-input" type="number" value="' + escapeHtml(p.resume_limit || 0) + '" placeholder="' + I18n.t('resume.limitPlaceholder') + '" ' +
        'onchange="updateParam(\'' + nodeId + '\',\'resume_limit\',parseInt(this.value)||0)"></div>';
    holder.innerHTML = html;
    canvas.updateNodeDisplay(nodeId);
}

/* Format -> file-extension map for the Save node. Keeps the filename's
   extension in sync whenever the user picks a different export format,
   instead of leaving a stale ".csv" on a JSON/Excel/... export. */
var FORMAT_EXTENSIONS = { csv: '.csv', json: '.json', excel: '.xlsx', txt: '.txt', html: '.html', markdown: '.md', pdf: '.pdf' };

function onOutputFormatChange(nodeId, fmt) {
    var node = canvas.nodes[nodeId];
    if (!node) return;
    var filename = node.params.filename || 'export.csv';
    var dot = filename.lastIndexOf('.');
    var base = dot > 0 ? filename.slice(0, dot) : filename;
    node.params.operation = 'save';
    node.params.format = fmt;
    node.params.filename = base + (FORMAT_EXTENSIONS[fmt] || '.csv');
    canvas.updateNodeDisplay(nodeId);
    canvas.saveState();
    openSettings(nodeId);
}

/* ── Which process nodes really call a model ──
 * The run-gate and the AI 实时导出 checkbox used to spell this rule out
 * separately, and the two had already begun to drift. backend/app.py
 * (_workflow_needs_llm) keeps the same list, because a workflow that never
 * reaches a model must not be blocked by a missing API key or an unpicked
 * Ollama tag. Note the opposite defaults: emotion/tendency ask the model
 * unless told not to, NER uses its rules unless told otherwise. The second
 * argument is the node's own ``operation``, which toWorkflowJSON also carries:
 * the backend reads that one first, so this has to as well. */
function llmModeLabel() {
    /* Which transport the “大模型” option names. Guarded on the BINDING, not on
       `window.CloudMode`: app.js declares it at top level, so it is a global lexical
       binding that never appears on window, and `if (window.X)` would read as "no flag"
       forever — which is the mistake this repo already documents once. */
    var cloud = typeof CloudMode !== 'undefined' && CloudMode.on;
    return I18n.t(cloud ? 'mode.llmCloud' : 'mode.llm');
}

function nodeNeedsLlm(params, nodeOperation) {
    var p = params || {};
    var op = p.operation || nodeOperation || '';
    /* An ANALYSIS node calls a model when one of its steps names an LLM op (topic_label /
       cluster_label / cluster_review) — the same set as the server's LLM_OPS in
       services/analysis/contracts.py. Walking only process ops let a scheduled canvas carrying
       such a step pass the save-time and fire-time verdict, crawl everything, and then die at
       the analysis node. Steps may be a list (API/steps shape) or a flat operation. */
    var llmStepOps = ['topic_label', 'cluster_label', 'cluster_review'];
    if (Array.isArray(p.steps)) {
        for (var i = 0; i < p.steps.length; i++) {
            var step = p.steps[i] || {};
            if (llmStepOps.indexOf(step.op || step.operation || '') >= 0) return true;
        }
    }
    if (llmStepOps.indexOf(op) >= 0) return true;
    /* The process half is answered by opCallsLlmProcess (workflow.js) — a deliberate mirror of the
       server's LLM_POLICY, pinned by test_frontend_contract.py against that registry. Keep the two
       in sync there; this panel must not grow its own second list. */
    if (opCallsLlmProcess(op, p)) return true;
    return false;
}

/* ── Two-table roles (analysis anti-join / crawl audit) ──
   A step that compares two tables decides its roles by CONNECTION ORDER: the first data
   wire is the table being worked on, the second is the other table. That rule lives in the
   engine (`engine/run/walk.py` reads `connections` in order); the panel only READS the same list
   so the user can check it without counting boxes. A name-node wire carries no rows and
   never occupies a role, so it is left out on both sides of the comparison. */
function upstreamTableParents(nodeId) {
    /* One implementation, in canvas.js: the node CARD names the same parents, and a
       canvas-only harness has no panel to ask. */
    if (typeof canvas === 'undefined' || !canvas || typeof canvas._tableParentsOf !== 'function') return [];
    return canvas._tableParentsOf(nodeId);
}

/* The two roles, printed with the parent each one is filled by. `swapped` names the state the
   executor will use, not the wiring order — otherwise the panel would describe a different
   question from the one the run asks. */
function twoTableRoleLine(nodeId, swapped, firstLabelKey, secondLabelKey) {
    var firstLabel = I18n.t(firstLabelKey);
    var secondLabel = I18n.t(secondLabelKey);
    if (swapped) {
        var swap = firstLabel;
        firstLabel = secondLabel;
        secondLabel = swap;
    }
    var parents = upstreamTableParents(nodeId);
    var html = '<div class="settings-group"><div style="font-size:11px;color:var(--text-dim);">' +
        I18n.t('settings.twoTableOrderHint') + '</div>';
    var labels = [firstLabel, secondLabel];
    for (var i = 0; i < parents.length; i += 1) {
        var role = labels[i] !== undefined ? labels[i] : I18n.t('settings.twoTableExtra');
        html += '<div style="font-size:12px;">' + (i + 1) + '. ' + escapeHtml(role) + '：' +
            escapeHtml(parents[i].label) + '</div>';
    }
    if (parents.length < 2) {
        html += '<div style="font-size:11px;color:var(--warn);">' + I18n.t('settings.twoTableNeedTwo') + '</div>';
    }
    html += '</div>';
    return html;
}

/* ── Shared settings UI helpers ── */
function renderParamInput(nodeId, p, key, labelKey, type, defVal, placeholder) {
    return '<div class="settings-group"><label class="settings-label">' + I18n.t(labelKey) + '</label>' +
        '<input class="settings-input" type="' + type + '" value="' + escapeHtml(p[key] !== undefined ? p[key] : defVal) + '" ' +
        (placeholder ? 'placeholder="' + escapeHtml(placeholder) + '" ' : '') +
        'onchange="updateParam(\'' + nodeId + '\',\'' + key + '\',this.value)"></div>';
}
function renderParamSelect(nodeId, p, key, labelKey, defVal, options) {
    var html = '<div class="settings-group"><label class="settings-label">' + I18n.t(labelKey) + '</label>' +
        '<select class="settings-select" onchange="updateParam(\'' + nodeId + '\',\'' + key + '\',this.value)">';
    html += selectOptionTags(
        options.map(function (o) {
            return { value: o.v, label: o.l || o.v };
        }),
        p[key],
        defVal
    );
    html += '</select></div>';
    return html;
}
function renderParamCheckbox(nodeId, p, key, labelKey, defVal) {
    var checked = boolParam(p[key], defVal);
    return '<div class="settings-group"><label class="settings-label">' +
        '<input type="checkbox" ' + (checked ? 'checked' : '') + ' ' +
        'onchange="updateParam(\'' + nodeId + '\',\'' + key + '\',this.checked)"> ' +
        I18n.t(labelKey) + '</label></div>';
}

/* ── The panels this file owns ──
   Each entry is the manifest's ``custom_renderer`` id. A companion module registers its own
   (`panels/node-*.js`); a generic schema form never lands here. */
registerSettingsRenderer('source', { html: renderSourceSettings });
registerSettingsRenderer('comment', { html: renderCommentSettings });
registerSettingsRenderer('accumulate', { html: renderAccumulateSettings });
registerSettingsRenderer('tokenize', { html: renderTokenizeSettings });
registerSettingsRenderer('output', { html: renderOutputSettings });
registerSettingsRenderer('resume', {
    html: renderResumeSettingsPanel,
    /* Both lists live on the server: the form paints empty and this fills it once the answer lands. */
    mounted: function (nodeId) {
        renderResumeSettings(nodeId);
    },
});
registerSettingsRenderer('upload', {
    html: renderUploadSettings,
    /* The dataset library is a fetch, not a declaration: the picker starts with the stored file. */
    mounted: function (nodeId) {
        dataNodes.loadDatasetOptions(nodeId);
    },
});
registerSettingsRenderer('process', {
    html: renderProcessSettings,
    /* The per-node model box starts with the stored tag and is repopulated from the daemon's list. */
    mounted: function (nodeId, node) {
        if (
            nodeNeedsLlm(node.params, node.operation) &&
            typeof LLMSettings !== 'undefined' &&
            LLMSettings.load().provider === 'ollama'
        ) {
            renderNodeModelSelect(nodeId);
        }
    },
});

