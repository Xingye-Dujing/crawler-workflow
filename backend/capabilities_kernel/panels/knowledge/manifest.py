"""The user's knowledge base: collections of notes, plus a tab over the assistant's memories."""

from capabilities_kernel.panel import PanelManifest, Placement

MANIFEST = PanelManifest(
    id='knowledge',
    title_key='panel.knowledge.title',
    category='workspace',
    placements=(Placement(host='island', region='main', order=38, renderer='knowledge', min_width=720),),
    permissions=('read:knowledge', 'write:knowledge'),
    resources=('knowledge.list', 'knowledge.search', 'knowledge.read'),
    actions=('knowledge.write', 'knowledge.import', 'knowledge.delete'),
    tools=(
        'knowledge_list',
        'knowledge_search',
        'knowledge_read',
        'knowledge_write',
        'knowledge_import',
        'knowledge_delete',
    ),
    skills=('knowledge_curator',),
    events=('knowledge.changed',),
)
