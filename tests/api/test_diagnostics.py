"""``POST /api/workflow/diagnostics`` — the schema the edit-time badges read.

The endpoint answers what each node emits (None = unknown) and what it reads, on the
EFFECTIVE graph (a disabled node is not judged) and without running anything. The
properties worth pinning: a crawl stays unknown, a topic_map answers its chart contract,
and a disabled node is dropped exactly as a run would.
"""

import pytest

pytestmark = pytest.mark.api


def test_a_crawl_is_unknown_and_a_topic_map_answers_its_contract(client):
    body = {
        'nodes': {
            's': {'id': 's', 'type': 'source', 'params': {'platform': 'zhihu', 'collect': 'posts'}},
            'a': {'id': 'a', 'type': 'analysis', 'params': {'steps': [{'op': 'topic_map', 'column': '正文'}]}},
        },
        'connections': [{'from': 's', 'to': 'a'}],
        'settings': {},
    }
    r = client.post('/api/workflow/diagnostics', json=body)
    assert r.status_code == 200
    data = r.get_json()
    assert data['ok'] is True
    assert data['columns']['s'] is None
    assert data['columns']['a'] == ['topic', 'pc1', 'pc2', 'prevalence_pct', 'doc_n', 'feature_words']
    assert 'reads' not in data, 'the browser no longer receives the read list it used to diff'


def test_a_disabled_node_is_not_reported(client):
    body = {
        'nodes': {
            'u': {'id': 'u', 'type': 'upload', 'params': {'enabled': False}},
        },
        'connections': [],
        'settings': {},
    }
    data = client.post('/api/workflow/diagnostics', json=body).get_json()
    assert 'u' not in data['columns'], 'a disabled node is not on the canvas a run sees'


def test_a_preflight_sample_reaches_the_entries(client, monkeypatch):
    """The route owns the store read, the engine owns the rule: a stored sample must show up as a
    per-node validation entry with the box (``param``) the panel outlines."""
    from services.validation import samples

    monkeypatch.setattr(samples, 'samples_for', lambda _workflow: {'v': [{'X': 1, 'Y': '很高'}]})
    body = {
        'nodes': {
            'p': {'id': 'p', 'type': 'upload', 'params': {'dataset_id': 'ds_1'}},
            'v': {'id': 'v', 'type': 'visualize', 'params': {'chart_type': 'bar', 'x_field': 'X', 'y_field': 'Y'}},
        },
        'connections': [{'from': 'p', 'to': 'v'}],
        'settings': {},
    }
    data = client.post('/api/workflow/diagnostics', json=body).get_json()
    entries = [entry for entry in data['validation']['entries'] if entry['id'] == 'v']
    assert [entry['code'] for entry in entries] == ['engine.chart_column_not_numeric']
    assert entries[0]['param'] == 'y_field'


def test_the_column_contract_reaches_the_entries(client, monkeypatch):
    """A consumer's declared reads against the producer's shape is the engine's verdict; the route
    supplies the shape (recorded schema first, declared contract second)."""
    from services.validation import contracts

    monkeypatch.setattr(contracts, 'columns_for', lambda _workflow: {'p': ['X'], 'v': None})
    body = {
        'nodes': {
            'p': {'id': 'p', 'type': 'upload', 'params': {'dataset_id': 'ds_1'}},
            'v': {'id': 'v', 'type': 'visualize', 'params': {'chart_type': 'bar', 'x_field': '词'}},
        },
        'connections': [{'from': 'p', 'to': 'v'}],
        'settings': {},
    }
    data = client.post('/api/workflow/diagnostics', json=body).get_json()
    entries = [entry for entry in data['validation']['entries'] if entry['id'] == 'v']
    assert [entry['code'] for entry in entries] == ['engine.missing_column']
    assert '词' in entries[0]['message']


def test_a_sample_read_failure_keeps_the_static_answer(client, monkeypatch):
    """A locked/missing run store may never take the badges down with it."""
    from services.validation import samples

    def boom(_workflow):
        raise RuntimeError('store locked')

    monkeypatch.setattr(samples, 'samples_for', boom)
    body = {
        'nodes': {'p': {'id': 'p', 'type': 'upload', 'params': {}}},
        'connections': [],
        'settings': {},
    }
    response = client.post('/api/workflow/diagnostics', json=body)
    assert response.status_code == 200
    data = response.get_json()
    assert data['ok'] is True
    assert any(entry['id'] == 'p' for entry in data['validation']['entries'])


def test_a_non_object_json_body_is_a_clean_refusal(client):
    # A body that IS present but is not an object (a JSON array) is refused, not read
    # as "no fields" — that is the case _json_body guards against.
    r = client.post('/api/workflow/diagnostics', json=[1, 2])
    assert r.status_code == 400


def test_a_node_whose_params_are_a_sentence_answers_instead_of_500(client):
    """The crash that blanked every badge: `node_params` assumed an object.

    ``upload.emit_columns`` read ``node_params(node).get('dataset_id')`` and an AI-written
    ``"params": "去重，按评论内容"`` made it raise AttributeError — an HTML 500 the canvas cannot
    parse, so every column badge silently disappeared. The shape is now a per-node problem the
    badge shows, and the rest of the graph is still answered.
    """
    body = {
        'nodes': {
            'u': {'id': 'u', 'type': 'upload', 'params': '去重，按评论内容'},
            'a': {'id': 'a', 'type': 'analysis', 'params': {'steps': [{'op': 'topic_map', 'column': '正文'}]}},
        },
        'connections': [{'from': 'u', 'to': 'a'}],
        'settings': {},
    }
    response = client.post('/api/workflow/diagnostics', json=body)
    assert response.status_code == 200
    data = response.get_json()
    assert data['ok'] is True
    assert data['columns']['u'] is None
    assert data['columns']['a'] == ['topic', 'pc1', 'pc2', 'prevalence_pct', 'doc_n', 'feature_words']
    assert data['problems']['u'][0]['code'] == 'params_shape'


def test_a_failed_column_check_logs_one_message_and_keeps_the_traceback(client, monkeypatch):
    """A plugin hook that raises is caught, but ``logger.exception(msg, exc)`` used to hand the
    exception as a %-format argument to a message with no placeholder, so logging raised
    "not all arguments converted" and threw away the traceback it was meant to capture."""
    import nodes.schema
    from api import diagnostics

    calls = []
    monkeypatch.setattr(nodes.schema, 'compute_columns', lambda *a, **k: (_ for _ in ()).throw(RuntimeError('boom')))
    monkeypatch.setattr(diagnostics.logger, 'exception', lambda *args, **kwargs: calls.append((args, kwargs)))

    body = {'nodes': {'u': {'id': 'u', 'type': 'upload', 'params': {}}}, 'connections': [], 'settings': {}}
    response = client.post('/api/workflow/diagnostics', json=body)
    assert response.status_code == 200
    assert response.get_json()['ok'] is False
    assert len(calls) == 1
    assert len(calls[0][0]) == 1  # only the message; the traceback comes from exc_info, not an arg


def test_diagnostics_carries_the_run_gates_validation(client):
    """The panel badges read the same rule body a run is gated by — one evaluator, two surfaces."""
    body = {
        'nodes': {'s': {'id': 's', 'type': 'source', 'params': {}}},
        'connections': [],
        'settings': {},
    }
    data = client.post('/api/workflow/diagnostics', json=body).get_json()
    validation = data['validation']
    mine = [entry for entry in validation['entries'] if entry['id'] == 's']
    codes = [entry['code'] for entry in mine]
    assert 'engine.source' in codes
    # A lone source has no downstream; the same one rule body that gates a run is on the badge.
    assert 'engine.source_no_downstream' in codes
    assert validation['perNode']['s'] == [entry['message'] for entry in mine]
    assert validation['messages'] == [entry['message'] for entry in validation['entries']]


def test_the_run_gate_is_its_own_endpoint_and_answers_by_name(client):
    """`/api/workflow/validate` is what the browser calls before POSTing a run.

    A source with no platform is refused by the matrix rule, and the answer carries both the flat
    list (the toast) and the per-node map (the badges) from that one pass.
    """
    body = {'nodes': {'s': {'id': 's', 'type': 'source', 'params': {}}}, 'connections': [], 'settings': {}}
    r = client.post('/api/workflow/validate', json=body)
    assert r.status_code == 200
    data = r.get_json()
    assert data['ok'] is True
    assert data['messages'], 'an empty platform is refused'
    assert data['perNode']['s'] == data['messages']
    assert 'engine.source' in [entry['code'] for entry in data['entries']]


def test_a_clean_canvas_passes_the_run_gate(client):
    body = {
        'nodes': {
            'n': {'id': 'n', 'type': 'name', 'params': {'workflow_name': 'x'}},
            'u': {'id': 'u', 'type': 'upload', 'params': {'dataset_id': 'd1'}},
            'o': {'id': 'o', 'type': 'output', 'params': {'operation': 'save', 'filename': 'x.csv'}},
        },
        'connections': [{'from': 'n', 'to': 'u'}, {'from': 'u', 'to': 'o'}],
        'settings': {},
    }
    data = client.post('/api/workflow/validate', json=body).get_json()
    assert data['messages'] == []
    assert data['perNode'] == {}


def test_the_run_gate_reads_the_payload_the_browser_actually_sends(client):
    """``workflow.validateDetailed`` posts ``{workflow: canvas.toWorkflowJSON()}`` — the same wrapper
    ``/api/workflow/execute`` takes, with ``nodes`` as a LIST. The route used to read only a flat
    ``body['nodes']`` dict, so every browser Run was refused with ``engine.empty_canvas`` while the
    canvas was full (measured 2026-12-01)."""
    body = {
        'workflow': {
            'nodes': [
                {'id': 'n', 'type': 'name', 'params': {'workflow_name': 'x'}},
                {'id': 'u', 'type': 'upload', 'params': {'dataset_id': 'd1'}},
                {'id': 'o', 'type': 'output', 'params': {'operation': 'save', 'filename': 'x.csv'}},
            ],
            'connections': [{'from': 'n', 'to': 'u'}, {'from': 'u', 'to': 'o'}],
            'settings': {'mode': 'serial', 'headless': True, 'disabledTypes': []},
        },
    }
    data = client.post('/api/workflow/validate', json=body).get_json()
    codes = [entry['code'] for entry in data['entries']]
    assert 'engine.empty_canvas' not in codes, 'the wrapped browser payload was read as an empty canvas'
    assert data['messages'] == []


def test_a_wrapped_source_payload_is_judged_by_its_own_rule(client):
    """The exact 2026-12-01 symptom: a Data Source node missing a required field, sent the way
    the browser sends it. The old reader answered “画布上没有任何节点”, so the source rule never
    ran — the gate told the user the wrong thing about the node they were looking at. The same
    node with its links is clean, so this pins both directions of the matrix rule. WeChat is the
    one mode with no session to probe, which keeps the case about the payload and not a login."""

    def source(urls):
        return {
            'workflow': {
                'nodes': [
                    {
                        'id': 's',
                        'type': 'source',
                        'params': {'platform': 'wechat', 'collect': 'posts', 'urls': urls},
                    },
                    {'id': 'o', 'type': 'output', 'params': {'operation': 'save', 'filename': 'x.csv'}},
                ],
                'connections': [{'from': 's', 'to': 'o'}],
                'settings': {},
            }
        }

    refused = client.post('/api/workflow/validate', json=source(''), headers={'X-Lang': 'zh'}).get_json()
    assert [entry['code'] for entry in refused['entries']] == ['engine.source']
    assert '文章链接' in refused['messages'][0]
    assert refused['perNode']['s'] == refused['messages']

    clean = client.post('/api/workflow/validate', json=source('https://mp.weixin.qq.com/s/x')).get_json()
    assert clean['messages'] == []


def test_a_payload_the_run_path_refuses_by_shape_answers_the_same_message(client):
    """A node without an id is refused BY NAME by ``begin_run``; the gate used to raise inside
    ``WorkflowEngine`` (``KeyError: 'id'``) and the browser could only say “校验不可用”. The same
    guard now answers the same sentence here, so the person sees what to fix."""
    body = {'workflow': {'nodes': [{'type': 'source', 'params': {}}], 'connections': [], 'settings': {}}}
    data = client.post('/api/workflow/validate', json=body).get_json()
    assert data['ok'] is True
    assert data['messages'] and 'id' in data['messages'][0].lower()
    assert data['entries'][0]['code'] == 'engine.workflow_shape'


def test_both_request_shapes_gate_one_graph(client):
    """The flat diagnostics shape and the wrapped run shape must answer identically — two readers
    of one payload is how the browser got a refusal the panel could not see."""
    nodes = [{'id': 's', 'type': 'source', 'params': {}}]
    flat = {'nodes': {node['id']: node for node in nodes}, 'connections': [], 'settings': {}}
    wrapped = {'workflow': {'nodes': nodes, 'connections': [], 'settings': {}}}
    first = client.post('/api/workflow/validate', json=flat).get_json()
    second = client.post('/api/workflow/validate', json=wrapped).get_json()
    assert first['messages'] and first['messages'] == second['messages']
    assert [entry['code'] for entry in first['entries']] == [entry['code'] for entry in second['entries']]
