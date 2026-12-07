"""Canvas files: saved workflows, their versions and the project directory they live in."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='workflows',
    title_key='panel.workflows.title',
    category='workflow',
    placements=(Placement(host='classic', region='dock', order=50, renderer='workflows'),),
)
