"""The saved Python script library: data for the local runtime, never a sandbox."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='python',
    title_key='panel.python.title',
    category='dev',
    capabilities=('python_exec',),
    placements=(Placement(host='island', region='main', order=35, renderer='python', min_width=640),),
)
