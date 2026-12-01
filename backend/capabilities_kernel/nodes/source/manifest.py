"""The source capability: one platform crawl, configured by the platform matrix.

A source node has no fixed parameter list. Which fields it offers depends on the platform, the
engine and the mode the user picked, and that matrix lives in ``capabilities/platforms/<id>.py``.
The manifest therefore declares no params and points the client at that matrix
(``ui.defaults_from='capabilities'``); its matrix-driven pre-run check lives with the executor
because it has to read the same matrix (feed shape, required fields, session, link ownership). What
the matrix cannot answer — whether the paid-for table is wired into anything — is a static rule here.
"""

from capabilities_kernel.manifest import (
    Ai,
    Docs,
    Execution,
    Identity,
    Manifest,
    Ports,
    Rule,
    Tests,
    Ui,
)

MANIFEST = Manifest(
    identity=Identity(
        id='source',
        kind='node',
        version='1.0.0',
        title_key='nodeType.source',
        category='data',
        order=1,
        description='Crawl one platform in one mode and emit its rows.',
        when_to_use='When the corpus is a platform search, a board, an author page or a link list.',
    ),
    params=(),
    ports=Ports(
        rows='table',
        inputs=1,
        opaque="a crawl table's columns come from the platform and mode, which no static view sees",
    ),
    execution=Execution(handler='nodes.executors.source:run'),
    validators=('nodes.executors.source:validate_node',),
    rules=(
        # A crawl is the most expensive node on the canvas, and with nothing downstream its rows are
        # paid for and never read. This is the same rule kind the name node uses — "connect to
        # something" stays one vocabulary in ``services.validation.engine`` — so the engine, the
        # canvas badge and the AI draft gate all refuse it by the same code. (Decision 2026-12-01:
        # a source-only canvas is no longer runnable; the name node's metadata-only twin keeps its
        # own separate rule.)
        Rule(
            kind='requires_output',
            code='engine.source_no_downstream',
            message_key='engine.source_no_downstream',
        ),
    ),
    ui=Ui(form='custom', custom_renderer='source', defaults_from='capabilities'),
    ai=Ai(
        summary=(
            '数据源 crawls one platform with one mode and emits that mode’s table (a search, a board, '
            'an author page, a note/article list, or one link list). The platform matrix decides the '
            'fields, the required values and whether the mode needs a saved login.'
        ),
        when_not_to_use=(
            'A local file corpus belongs on node.upload; comments under known links belong on node.comment.',
        ),
        prerequisites=(
            'A platform and a mode this build offers; the matrix answers both.',
            'A saved login for a mode whose session is required.',
            'Reachable network for the platform.',
        ),
        steps=(
            'Pick a platform, then an engine (Selenium or CatBus) and a mode; the form shows that cell’s fields.',
            'Fill the mode’s required fields (a keyword, a board, a link list or an author link).',
            'Pick the login account when the mode needs a session; anonymous modes are not asked.',
            'Wire it into the node that consumes its table (analysis, process, visualize or save).',
        ),
        examples=(
            {
                'type': 'source',
                'params': {
                    'platform': 'zhihu',
                    'mode': 'posts',
                    'keyword': '人工智能',
                    'target_count': 100,
                    'account': 'default',
                },
            },
        ),
        template={
            'type': 'source',
            'params': {'platform': 'zhihu', 'mode': 'posts', 'keyword': 'AI', 'target_count': 100},
        },
        failures=(
            'No platform: engine.source_no_platform.',
            'A platform/mode this matrix does not offer: engine.source_unknown_platform / _unknown_mode.',
            'A missing required field: engine.source_missing; a value off the offered list: engine.source_bad_option.',
            'A session-required mode whose account holds no login: the preflight keys.',
            'Nothing wired downstream: engine.source_no_downstream.',
        ),
        acceptance=(
            'The run stores rows with the columns the mode declares.',
            'A login wall or risk page is named in the console, never settled as an empty table.',
        ),
    ),
    tests=Tests(contracts=('tests/unit/capabilities/test_source_manifest.py',)),
    docs=Docs(
        page='docs/capabilities/nodes/source.md',
        skill='docs/capabilities/skills/nodes/source.md',
    ),
)
