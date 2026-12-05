/* The canvas the assistant reads.
 *
 * The assistant and its tools run on the server and cannot look at this page. They ask
 * ``services.active_workflow`` (the record written here) which canvas is open and in which of four
 * states: new (empty, never saved), unsaved (no file yet — a new canvas after edits, or an AI draft
 * that was loaded), opened (a saved file, untouched) or edited (a saved file with unsaved edits).
 * Before this file existed the record kept whatever an older build last wrote, so after 载入画布 the
 * assistant still described the OLD canvas.
 *
 * Why a companion instead of lines in workflow.js/canvas.js: both are at their frozen line budget,
 * and the page budget may only shrink. This file adds the members (one `workflow` global, assigned
 * like every other split) and WRAPS the chokepoints that already exist — saveState (every structural
 * edit), markSaved (save/load/new baseline), _notifyOutlineActive (selection), _persistOpenFile
 * (file identity) and reloadOpenFile (boot) — so the reporter cannot drift from the canvas.
 * index.html loads it after workflow.js and tests/frontend/splits.json lists it as a companion.
 */
(function () {
    if (typeof workflow === 'undefined' || typeof canvas === 'undefined') return;
    if (workflow._activeReporterInstalled) return;
    workflow._activeReporterInstalled = true;

    Object.assign(workflow, {
        activeState() {
            const file = this.currentFile || '';
            const dirty = typeof canvas !== 'undefined' && !!canvas.dirty;
            if (!file) return dirty ? 'unsaved' : 'new';
            return dirty ? 'edited' : 'opened';
        },

        _activeReportBody() {
            let draft = null;
            let nodes = 0;
            try {
                if (typeof canvas !== 'undefined' && canvas.toWorkflowJSON) {
                    draft = canvas.toWorkflowJSON({ expandReusable: false });
                    nodes = Object.keys(canvas.nodes || {}).length;
                }
            } catch (e) {
                draft = null;
            }
            return {
                file: this.currentFile || '',
                name: this.runName(),
                state: this.activeState(),
                dirty: typeof canvas !== 'undefined' && !!canvas.dirty,
                selected_node: (typeof canvas !== 'undefined' && canvas.selectedNode) || '',
                nodes: nodes,
                draft: draft,
            };
        },

        reportActive() {
            try {
                if (this._activeReportTimer) {
                    clearTimeout(this._activeReportTimer);
                    this._activeReportTimer = null;
                }
                if (typeof fetch !== 'function') return;
                fetch('/api/ai/ws/active-workflow', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(this._activeReportBody()),
                }).catch(function () {
                    /* an offline page keeps the previous record; the next edit re-reports */
                });
            } catch (e) {
                /* a page that refuses the request must not break the canvas action that asked */
            }
        },

        /* Edits come in bursts (a drag, a rename, a param keystroke); the record may be a little
           behind, not exact for every intermediate graph. markSaved cancels this timer by
           reporting immediately, so a save never leaves a stale "edited" behind it. */
        scheduleActiveReport() {
            const self = this;
            if (this._activeReportTimer) clearTimeout(this._activeReportTimer);
            const fire = function () {
                self._activeReportTimer = null;
                self.reportActive();
            };
            /* Tagged so a harness counting debounce timers can tell this reporter from autosave. */
            fire._activeReport = true;
            this._activeReportTimer = setTimeout(fire, 600);
        },
    });

    function wrap(target, name, after) {
        const original = target[name];
        if (typeof original !== 'function') return;
        target[name] = function () {
            const out = original.apply(this, arguments);
            after();
            return out;
        };
    }

    wrap(canvas, 'saveState', () => workflow.scheduleActiveReport());
    wrap(canvas, 'markSaved', () => workflow.reportActive());
    wrap(canvas, '_notifyOutlineActive', () => workflow.scheduleActiveReport());
    wrap(workflow, '_persistOpenFile', () => workflow.scheduleActiveReport());
    wrap(workflow, 'forgetOpenFile', () => workflow.reportActive());
    /* reloadOpenFile is async: the report must wait for the file to land. */
    const reload = workflow.reloadOpenFile;
    if (typeof reload === 'function') {
        workflow.reloadOpenFile = async function () {
            const out = await reload.apply(this, arguments);
            workflow.reportActive();
            return out;
        };
    }
})();
