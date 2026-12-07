"""The plugin manager: installed packs, their health, and the one switch that withdraws them."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='plugins',
    title_key='panel.plugins.title',
    category='system',
    placements=(Placement(host='island', region='main', order=25, renderer='plugins', min_width=640),),
)
