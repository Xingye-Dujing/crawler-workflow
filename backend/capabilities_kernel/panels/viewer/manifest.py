"""One export file as a document: PDF pages, CSV rows, Markdown/text, images."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='viewer',
    title_key='panel.viewer.title',
    category='data',
    placements=(Placement(host='island', region='main', order=45, renderer='viewer', min_width=720),),
)
