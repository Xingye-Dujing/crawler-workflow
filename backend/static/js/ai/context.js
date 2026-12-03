/* Page context for the assistant. The browser sends IDs and, for an unsaved canvas, the draft the
 * page already owns; the server re-reads every saved fact from its own stores. */
const AIContext = {
    manual: { dataset_id: '', run_id: '' },

    setManual(patch) {
        this.manual = Object.assign({}, this.manual, patch || {});
    },

    canvasDraft() {
        try {
            if (typeof canvas !== 'undefined' && canvas && typeof canvas.serializeDraft === 'function') {
                const draft = canvas.serializeDraft();
                if (draft && typeof draft === 'object') {
                    /* ``getState()`` keys nodes BY ID (``{node-1: {...}}``) while the server's
                       context builder takes a LIST and refuses anything else by name — the map
                       was sent as-is, so the canvas section of the context was dropped and the
                       bar read "节点 undefined" (an object has no ``.length``). Unwrap it here,
                       where the page's model is known, and send the shape the contract names. */
                    const raw = draft.nodes && typeof draft.nodes === 'object' ? draft.nodes : {};
                    const nodes = Array.isArray(raw) ? raw : Object.values(raw);
                    const sel = canvas.selectedNode;
                    return {
                        unsaved: true,
                        nodes: nodes,
                        connections: Array.isArray(draft.connections) ? draft.connections : [],
                        selectedNode: (sel && typeof sel === 'object') ? String(sel.id || '') : String(sel || ''),
                    };
                }
            }
        } catch (e) {
            /* a half-restored canvas must not stop the assistant from opening */
        }
        return null;
    },

    /* The open file is a SESSION fact, not a message fact: a question can be asked without any
       canvas in the prompt. `workflow.currentFile` is the page's own answer, and the saved name is
       what runs are filed under; both travel together so the server never has to guess. */
    identity() {
        let file = '';
        let name = '';
        let dirty = false;
        try {
            if (typeof workflow !== 'undefined' && workflow) {
                file = String(workflow.currentFile || '');
                name = typeof workflow.runName === 'function' ? String(workflow.runName() || '') : '';
            }
            if (typeof canvas !== 'undefined' && canvas) dirty = !!canvas.dirty;
        } catch (e) {
            /* a booting canvas has no identity yet */
        }
        return { file: file, name: name, dirty: dirty };
    },

    collect() {
        const draft = this.canvasDraft();
        const identity = this.identity();
        const context = {
            page: 'canvas',
            dataset_id: this.manual.dataset_id || '',
            run_id: this.manual.run_id || '',
            workflow: identity,
        };
        if (draft) {
            draft.workflow = identity;
            context.canvas = draft;
        }
        return context;
    },

    summary(context) {
        const items = [];
        if (context.canvas) items.push((context.canvas.nodes || []).length + ' nodes');
        if (context.workflow && context.workflow.file) items.push(context.workflow.file);
        if (context.dataset_id) items.push('dataset');
        if (context.run_id) items.push('run');
        return items.join(' · ');
    },

    /* Tell the server which canvas is open, so `workflow_current` / `workflow_node` and an MCP
       client answer from the same fact the page shows. Debounced: a drag or a selection must not
       turn into one request per frame. */
    report(force) {
        if (this._reportTimer && !force) return;
        const send = () => {
            this._reportTimer = null;
            const draft = this.canvasDraft();
            const identity = this.identity();
            const payload = {
                file: identity.file,
                name: identity.name,
                dirty: identity.dirty,
                selected_node: draft ? draft.selectedNode : '',
                nodes: draft ? (draft.nodes || []).length : 0,
                draft: draft,
            };
            const signature = JSON.stringify([payload.file, payload.name, payload.dirty, payload.selected_node, payload.nodes]);
            if (!force && signature === this._reported) return;
            this._reported = signature;
            try {
                AIHttp.post('/active-workflow', payload).catch(() => {});
            } catch (e) {
                /* the report is an optimisation for server-side tools; a failed post changes nothing */
            }
        };
        if (force) send();
        else this._reportTimer = setTimeout(send, 400);
    },
};

window.AIContext = AIContext;

/* Selection and edits do not fire one central event; a light signature check is enough to keep the
   server's copy within a couple of seconds of the page. It sends nothing while the signature is
   unchanged. */
if (typeof window !== 'undefined') {
    setInterval(() => AIContext.report(false), 2500);
}
