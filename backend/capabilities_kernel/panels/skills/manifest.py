"""Built-in and user skills: what the assistant knows how to do, and how to fork a built-in."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='skills',
    title_key='panel.skills.title',
    category='ai',
    placements=(Placement(host='island', region='main', order=20, renderer='skills', min_width=640),),
)
