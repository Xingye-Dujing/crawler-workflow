"""Produced files: run exports, AI proposals, bounded lineage and one viewer door."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='artifacts',
    title_key='panel.artifacts.title',
    category='data',
    placements=(Placement(host='island', region='main', order=40, renderer='artifacts', min_width=720),),
)
