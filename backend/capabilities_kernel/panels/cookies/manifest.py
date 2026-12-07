"""Login state and cookies: which account has a usable session, and the capture window."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='cookies',
    title_key='panel.cookies.title',
    category='account',
    placements=(Placement(host='classic', region='dock', order=60, renderer='cookies'),),
)
