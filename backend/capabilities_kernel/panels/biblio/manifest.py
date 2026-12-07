"""Bibliometrics: imported literature, the built graph and its chart entry points."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='biblio',
    title_key='panel.biblio.title',
    category='analysis',
    placements=(Placement(host='classic', region='dock', order=100, renderer='biblio'),),
)
