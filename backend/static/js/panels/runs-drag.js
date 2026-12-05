/* A run row can be dragged into the AI workspace as the same reference the @ picker adds.
 * Split out of runs.js to keep that panel inside its one-file budget. */
Object.assign(runsManager, {
    dragStart(event) {
        var row = event.currentTarget, id = row.getAttribute('data-run-id') || '';
        if (!id || !event.dataTransfer) return;
        event.dataTransfer.effectAllowed = 'copy';
        event.dataTransfer.setData('application/x-cixi-ref', JSON.stringify({
            kind: 'run', id: id, label: row.getAttribute('data-run-name') || id,
        }));
    },
});
