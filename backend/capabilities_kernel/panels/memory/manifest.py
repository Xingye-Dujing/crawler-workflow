"""What the user asked the assistant to remember: short facts, listed and removable."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='memory',
    title_key='panel.memory.title',
    category='ai',
    placements=(Placement(host='island', region='main', order=30, renderer='memory', min_width=520),),
)
