"""Run monitors: armed rules and the deliveries they produced, as a side surface."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='monitors',
    title_key='panel.monitors.title',
    category='ai',
    events=('run.finished',),
    placements=(Placement(host='island', region='side', order=50, renderer='monitors', min_width=320),),
)
