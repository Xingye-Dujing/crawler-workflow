/* The active .cixi/ project: one server-side binding, shared with the CLI (`cixi project open`).
 *
 * Binding makes the canvas's existing /api/workflow/* routes save/load/list inside
 * <project>/.cixi/workflows. This file is split out of panels/files.js so that frozen module does not
 * grow; the panel calls `wfFiles.openProjectDir()` / `wfFiles.closeProjectDir()` by name.
 */
Object.assign(wfFiles, {
    async openProjectDir() {
        const path = await showDialog({
            message: I18n.t('wfDir.prompt'),
            input: { placeholder: '~/papers/my-paper' },
            buttons: [
                { label: I18n.t('dialog.cancel'), value: null },
                { label: I18n.t('dialog.confirm'), primary: true },
            ],
        });
        if (!path) return;
        const result = await fetchJSON('/api/projects/open', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ root: String(path) }),
        }).catch(function () {
            return null;
        });
        if (!result || !result.ok) {
            this._showProjectRefusal(result);
            return;
        }
        showToast(I18n.t('wfDir.opened', { name: result.name || '' }));
        await this.refresh();
        await this.refreshProjectDir();
    },

    async closeProjectDir() {
        const result = await fetchJSON('/api/projects/close', { method: 'POST' }).catch(function () {
            return null;
        });
        if (result && !result.ok) {
            this._showProjectRefusal(result);
            return;
        }
        await this.refresh();
        await this.refreshProjectDir();
    },

    _showProjectRefusal(result) {
        // A run in flight is the one refusal the user can fix; say so instead of echoing English.
        showToast(result && result.key === 'project.busy' ? I18n.t('wfDir.busy') : (result && result.error) || I18n.t('wfDir.failed'));
    },

    /* The owner's boundary editor: the CLI has `cixi project policy[_write]`; without this the
       panel could only ask the reader to hand-edit project.json. The groups and their legality are
       the server's answer — this dialog never keeps a second list. */
    async editProjectPolicy() {
        var current = await fetchJSON('/api/projects/policy').catch(function () {
            return null;
        });
        if (!current || !current.ok) {
            showToast((current && current.error) || I18n.t('wfDir.policyFailed'));
            return;
        }
        if (!current.active) {
            showToast(I18n.t('wfDir.policyNoProject'));
            return;
        }
        var allowed = current.allowed_groups || [];
        var groups = current.groups || [];
        var restricted = allowed.length > 0;
        var answer = await showDialog({
            message: I18n.t('wfDir.policyHint'),
            fields: [
                {
                    id: 'wf-policy-mode',
                    type: 'select',
                    label: I18n.t('wfDir.policyMode'),
                    value: restricted ? 'allow' : 'all',
                    options: [
                        { value: 'all', label: I18n.t('wfDir.policyAll') },
                        { value: 'allow', label: I18n.t('wfDir.policyAllow') },
                    ],
                },
            ],
            toggles: groups.map(function (group) {
                return { id: 'wf-policy-group-' + group, label: group, checked: !restricted || allowed.indexOf(group) >= 0 };
            }),
            buttons: [
                { label: I18n.t('dialog.cancel'), value: null },
                { label: I18n.t('dialog.confirm'), primary: true, collect: true, value: 'save' },
            ],
        });
        if (!answer || answer.value !== 'save') return;
        var mode = (answer.fields || {})['wf-policy-mode'] || 'all';
        var picked = groups.filter(function (group) {
            return !!(answer.toggles || {})['wf-policy-group-' + group];
        });
        if (mode === 'allow' && !picked.length) {
            showToast(I18n.t('wfDir.policyNeedGroup'));
            return;
        }
        var saved = await fetchJSON('/api/projects/policy', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ allowed_groups: mode === 'allow' ? picked : [] }),
        }).catch(function () {
            return null;
        });
        if (!saved || !saved.ok) {
            showToast((saved && saved.error) || I18n.t('wfDir.policyFailed'));
            return;
        }
        showToast(I18n.t('wfDir.policySaved'));
    },

    async refreshProjectDir() {
        var chip = document.getElementById('wf-project-active');
        if (!chip) return;
        const result = await fetchJSON('/api/projects/status').catch(function () {
            return null;
        });
        chip.textContent =
            result && result.active ? I18n.t('wfDir.active', { name: result.name || '' }) : I18n.t('wfDir.none');
    },
});

document.addEventListener('DOMContentLoaded', function () {
    if (typeof wfFiles !== 'undefined' && wfFiles.refreshProjectDir) wfFiles.refreshProjectDir();
});
