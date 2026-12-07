"""Exported files: the grouped artifact tree, its previews and its download actions."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='exports',
    title_key='panel.exports.title',
    category='data',
    events=('export.added',),
    placements=(Placement(host='classic', region='dock', order=30, renderer='exports'),),
)
