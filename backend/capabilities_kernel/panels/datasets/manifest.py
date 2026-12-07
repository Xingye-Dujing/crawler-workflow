"""Datasets: the stored tables, their columns and the import/merge entry points."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='datasets',
    title_key='panel.datasets.title',
    category='data',
    placements=(Placement(host='classic', region='dock', order=40, renderer='datasets'),),
)
