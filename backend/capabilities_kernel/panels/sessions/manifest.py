"""The conversation list: a side surface, kept beside whatever main panel is open."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='sessions',
    title_key='panel.sessions.title',
    category='workspace',
    placements=(Placement(host='island', region='side', order=10, renderer='sessions'),),
)
