"""Scheduled runs: which canvas runs on which clock, and the task's own last-run history."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='schedules',
    title_key='panel.schedules.title',
    category='workflow',
    events=('run.finished',),
    placements=(Placement(host='classic', region='dock', order=80, renderer='schedules'),),
)
