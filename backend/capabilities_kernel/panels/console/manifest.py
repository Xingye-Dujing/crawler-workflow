"""The run console: the live log and its per-workflow history, a bottom-docked panel."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='console',
    title_key='panel.console.title',
    category='workflow',
    placements=(Placement(host='classic', region='dock', order=10, renderer='console'),),
)
