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
 *
 * Ownership: tabs/windows share ONE per-account record, so a report says which page is the one the
 * user is looking at (`focused`) and which page it came from (`client`). The server lets only the
 * focused page claim the record; the others are kept as `other_canvases`, never as "the canvas".
 */
/* The canvas listens on `document`; a key pressed while the reader is in the AI dock (or has text
   selected there) is not a canvas shortcut. Delete used to remove a node behind the panel. */
function _aiOwnsFocus(target) {
    const dock = '.cixi-ai-root, [data-slot="ai-dock"]';
    if (target && target.closest && target.closest(dock)) return true;
    try {
        const selection = typeof window !== 'undefined' && window.getSelection && window.getSelection();
        const anchor = selection && selection.anchorNode;
        const element = anchor && (anchor.nodeType === 1 ? anchor : anchor.parentElement);
        return !!(element && element.closest && element.closest(dock));
    } catch (e) {
        return false;
    }
}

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

        /* This page's own id, so the record can tell "the window I am in reported again" from
           "another window is open". Per TAB (sessionStorage): a reload keeps it, so the page does
           not become its own ghost in `other_canvases`. */
        _activeClientId() {
            if (this._activeClient) return this._activeClient;
            var id = '';
            try {
                id = sessionStorage.getItem('crawler_page_client') || '';
                if (!id) {
                    id = 'page-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 8);
                    sessionStorage.setItem('crawler_page_client', id);
                }
            } catch (e) {
                /* no sessionStorage: a per-load id is still better than none */
                id = id || 'page-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2, 8);
            }
            this._activeClient = id;
            return id;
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
                client: this._activeClientId(),
                focused: claimsCanvas(),
            };
        },

        reportActive() {
            /* Tabs and windows share ONE per-account record, so the page says whether it is the one
               the user is looking at (`focused`) and the server lets only that page claim the
               record. A background page still reports — its summary is what lets the assistant say
               "another window has X open" instead of claiming there is nothing. */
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

    /* Installed once per page: the record follows the window the user is in. */
    claimOnFocus();

    /* ─── The clean baseline a reload must not lose ───
       `markSaved` records the canvas at the point it matched a file on disk, but that baseline lives
       only in memory while the draft it describes survives in localStorage. Under 手动保存 the boot
       deliberately does NOT re-read the open file (an autosave-less draft may hold hours of work),
       so a reload restored the draft and left `_cleanState` null: an untouched open file read as
       unsaved work — the dirty dot, the beforeunload warning and `workflow_current`'s `state` all
       said "edited". Keeping the baseline beside the draft answers the truth after the reload:
       still equal to it → opened, moved on since → edited. */
    const CLEAN_KEY = 'crawler_clean_state';

    /* Focus is ownership. The record answers "which canvas does the user have in front of them",
       and the OS gives exactly one window focus, so a page that is hidden or unfocused must not
       claim it. A harness/desktop shell that cannot answer `hasFocus` is treated as focused rather
       than silently never reporting. */
    function claimsCanvas() {
        if (typeof document === 'undefined') return true;
        if (document.visibilityState === 'hidden') return false;
        return typeof document.hasFocus === 'function' ? document.hasFocus() : true;
    }

    /* Regaining focus (or becoming visible again) IS the moment this page becomes the user's
       canvas: claim it at once instead of waiting for the next edit or the 30-second tick. */
    function claimOnFocus() {
        if (workflow._activeFocusClaim) return;
        workflow._activeFocusClaim = true;
        if (typeof document !== 'undefined' && document.addEventListener) {
            document.addEventListener('visibilitychange', function () {
                if (claimsCanvas()) workflow.reportActive();
            });
        }
        if (typeof window !== 'undefined' && window.addEventListener) {
            window.addEventListener('focus', function () {
                workflow.reportActive();
            });
        }
    }

    function rememberClean() {
        try {
            if (typeof canvas._cleanState === 'string') localStorage.setItem(CLEAN_KEY, canvas._cleanState);
        } catch (e) {
            /* storage refused: the reload falls back to treating the draft as unsaved work */
        }
    }

    /* A canvas with no file has no saved baseline: whatever it holds is unsaved work (or, for an
       empty one, the new canvas). Used by 载入画布's detach and by a remembered file that is gone. */
    function dropClean() {
        try {
            localStorage.removeItem(CLEAN_KEY);
        } catch (e) {
            /* nothing to drop */
        }
        canvas._cleanState = null;
        canvas._refreshDirty();
    }

    /* The draft on screen came back from localStorage; `currentFile` says which saved file it
       belongs to. Only that file can be its baseline, so a named-and-identified canvas adopts the
       stored one and recomputes the flag from it. */
    function recallClean() {
        if (!workflow.currentFile || typeof canvas._cleanState === 'string') return;
        let clean = null;
        try {
            clean = localStorage.getItem(CLEAN_KEY);
        } catch (e) {
            clean = null;
        }
        if (!clean) return;
        canvas._cleanState = clean;
        canvas._refreshDirty();
    }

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
    wrap(canvas, 'markSaved', () => {
        rememberClean();
        workflow.reportActive();
    });
    wrap(canvas, '_notifyOutlineActive', () => workflow.scheduleActiveReport());
    wrap(workflow, '_persistOpenFile', () => workflow.scheduleActiveReport());
    wrap(workflow, 'forgetOpenFile', () => {
        dropClean();
        workflow.reportActive();
    });
    /* reloadOpenFile is async: the report must wait for the file to land. The baseline is recalled
       BEFORE the report, so the record says "opened" for an untouched file instead of "edited" —
       which is the answer the assistant gives the user. */
    const reload = workflow.reloadOpenFile;
    if (typeof reload === 'function') {
        workflow.reloadOpenFile = async function () {
            const out = await reload.apply(this, arguments);
            recallClean();
            workflow.reportActive();
            return out;
        };
    }
})();
