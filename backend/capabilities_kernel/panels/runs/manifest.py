"""Run records: what each run did, which nodes settled, and what can be resumed."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='runs',
    title_key='panel.runs.title',
    category='workflow',
    events=('run.finished',),
    placements=(Placement(host='classic', region='dock', order=20, renderer='runs'),),
)
