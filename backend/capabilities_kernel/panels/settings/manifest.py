"""Provider, model, key, spend and context scope: a settings sheet, never hidden."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='settings',
    title_key='panel.settings.title',
    category='system',
    placements=(
        Placement(host='island', region='settings', order=90, renderer='settings', required=True),
        Placement(host='classic', region='dock', order=110, renderer='settings'),
    ),
)
