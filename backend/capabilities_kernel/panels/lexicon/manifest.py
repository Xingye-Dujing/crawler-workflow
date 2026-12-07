"""The editable lexicon: stop words, sentiment words and the terms a tokenizer should keep."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='lexicon',
    title_key='panel.lexicon.title',
    category='analysis',
    placements=(Placement(host='classic', region='dock', order=70, renderer='lexicon'),),
)
