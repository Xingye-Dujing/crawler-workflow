"""The conversation: the island's home surface, always installed and never hidden."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='chat',
    title_key='panel.chat.title',
    category='workspace',
    placements=(Placement(host='island', region='main', order=0, renderer='chat', required=True),),
)
