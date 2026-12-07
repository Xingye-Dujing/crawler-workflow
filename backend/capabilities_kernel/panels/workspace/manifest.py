"""The working folder a conversation may read and write; local hosts only."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='workspace',
    title_key='panel.workspace.title',
    category='workspace',
    capabilities=('user_files',),
    local_only=True,
    placements=(Placement(host='island', region='main', order=60, renderer='workspace', min_width=520),),
)
