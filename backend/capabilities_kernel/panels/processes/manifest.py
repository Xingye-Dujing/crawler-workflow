"""The process panel: this server's own threads and the runs they are driving."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='processes',
    title_key='panel.processes.title',
    category='system',
    placements=(Placement(host='classic', region='dock', order=90, renderer='processes'),),
)
