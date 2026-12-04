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

    async refreshProjectDir() {
        const chip = document.getElementById('wf-project-active');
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
