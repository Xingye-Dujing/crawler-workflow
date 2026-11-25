"""The MiKTeX compile node + PDF output, driven offline with a FAKE xelatex.

The compiler is the user's own MiKTeX, so nothing here shells out: ``find_xelatex`` and the
compile process (``subprocess.Popen``) are stood in for exactly the way ``test_report_api``
does for Chrome, which lets the node's real branches be checked without a TeX install — a
chart that emits LaTeX, one that emits neither box (rejected before a run), and a missing
``xelatex`` (the node FAILS with a named reason, the run does not crash and no half-written
PDF is left).
"""

import base64
import os

import pytest
from latex_doubles import fake_popen
from run_wait import run_finished

import services.charts.pdf as latex_compile

pytestmark = [pytest.mark.api, pytest.mark.serial]

RECORDS = [
    {'城市': 'Sanya', '分数': 3},
    {'城市': 'Haikou', '分数': 5},
]


def _node(nid, ntype, params=None, operation=''):
    node = {'id': nid, 'type': ntype, 'title': ntype, 'params': params or {}}
    if operation:
        node['operation'] = operation
    return node


def _wf(nodes, conns):
    return {'nodes': nodes, 'connections': conns, 'settings': {'mode': 'serial'}}


def _staged_pdfs(exports, nid):
    """The PDFs one compile node staged, whatever run id prefixes the name.

    The staged name is ``<run id>-compile-<node id>.pdf`` (run-scoped on purpose: a per-node name
    collided across canvases, so a second run replaced the file the first run's ledger pointed at).
    A test that hardcoded the old name would pin the collision back.
    """
    prefixed = sorted(path.name for path in exports.rglob(f'*-compile-{nid}.pdf'))
    return prefixed or sorted(path.name for path in exports.rglob(f'compile-{nid}.pdf'))


def _fake_xelatex_run(writes=True, returncode=0, stderr=b''):
    """Honour ``-output-directory <dir> main.tex`` by creating (or refusing) ``<dir>/main.pdf``.

    The production code launches a PROCESS (``Popen``) so a compile can be timed out and
    reaped; the double therefore has to be a Popen, not the ``subprocess.run`` this used to
    stand in for. A stale run-shaped double passes on a machine with TeX and runs the real
    binary on a runner without it.
    """
    return fake_popen(writes=writes, returncode=returncode, stderr=stderr)


def _upload(client, paste):
    return paste(RECORDS, name='compile.csv')


class TestCompileService:
    def test_compose_merges_figure_and_table_into_one_document(self):
        df = __import__('pandas').DataFrame(RECORDS)
        fig = latex_compile.LatexChartService.to_latex_document(df, 'bar', x='城市', y='分数', title='柱')
        tab = latex_compile.LatexChartService.to_latex_table(df, 'bar', x='城市', y='分数', title='柱')
        merged = latex_compile.compose_tex([fig, tab])
        # ONE document: a single preamble, a single body, both contents carried through.
        assert merged.count(r'\documentclass') == 1, 'merging two standalones must not double the preamble'
        assert merged.count(r'\begin{document}') == 1 and merged.count(r'\end{document}') == 1
        assert r'\begin{axis}' in merged, 'the figure body survived the merge'
        assert r'\toprule' in merged, 'the three-line table body survived the merge'
        assert 'Sanya' in merged, 'the data labels ride into the composed document'

    def test_no_xelatex_is_a_named_refusal_not_a_crash(self, tmp_path, monkeypatch):
        monkeypatch.setattr(latex_compile, 'find_xelatex', lambda: '')
        out, name = latex_compile.compile_pdf(
            r'\documentclass{standalone}\begin{document}x\end{document}', 'x.pdf', str(tmp_path)
        )
        assert 'error' in out and name == ''
        assert not (tmp_path / 'x.pdf').exists()

    def test_a_failed_xelatex_leaves_no_half_written_pdf(self, tmp_path, monkeypatch):
        monkeypatch.setattr(latex_compile, 'find_xelatex', lambda: 'xelatex')
        monkeypatch.setattr(latex_compile.subprocess, 'Popen', _fake_xelatex_run(False, returncode=1, stderr=b'boom'))
        out, _name = latex_compile.compile_pdf('x', 'x.pdf', str(tmp_path))
        assert 'error' in out and not (tmp_path / 'x.pdf').exists()


class TestCompileNodeAndPdf:
    def test_compile_node_stages_a_pdf(self, client, app_module, paste, data_root, monkeypatch):
        monkeypatch.setattr(latex_compile, 'find_xelatex', lambda: 'xelatex')
        monkeypatch.setattr(latex_compile.subprocess, 'Popen', _fake_xelatex_run(True))
        ds = _upload(client, paste)
        workflow = _wf(
            [
                _node('node-1', 'upload', {'dataset_id': ds, 'row_count': 2}),
                _node(
                    'node-2',
                    'visualize',
                    {'chart_type': 'bar', 'x_field': '城市', 'y_field': '分数', 'engine': 'echarts'},
                ),
                _node('cmpA', 'compile'),
            ],
            [{'from': 'node-1', 'to': 'node-2'}, {'from': 'node-2', 'to': 'cmpA'}],
        )
        started = client.post('/api/workflow/execute', json={'workflow': workflow, 'workflow_name': 'cmp'})
        assert started.get_json()['ok'] is True
        assert run_finished(app_module)
        assert _staged_pdfs(data_root / 'data' / 'exports', 'cmpA'), 'the compile node must stage a PDF'

    def test_visualize_to_output_writes_a_pdf(self, client, app_module, paste, data_root, monkeypatch):
        monkeypatch.setattr(latex_compile, 'find_xelatex', lambda: 'xelatex')
        monkeypatch.setattr(latex_compile.subprocess, 'Popen', _fake_xelatex_run(True))
        ds = _upload(client, paste)
        workflow = _wf(
            [
                _node('node-1', 'upload', {'dataset_id': ds, 'row_count': 2}),
                _node(
                    'node-2',
                    'visualize',
                    {'chart_type': 'bar', 'x_field': '城市', 'y_field': '分数', 'engine': 'echarts'},
                ),
                _node('node-3', 'output', {'operation': 'save', 'format': 'pdf', 'filename': 'myfig.pdf'}, 'save'),
            ],
            [{'from': 'node-1', 'to': 'node-2'}, {'from': 'node-2', 'to': 'node-3'}],
        )
        client.post('/api/workflow/execute', json={'workflow': workflow, 'workflow_name': 'vizpdf'})
        assert run_finished(app_module)
        assert list((data_root / 'data' / 'exports').rglob('myfig.pdf')), 'a chart wired to a save must export a PDF'

    def test_compile_to_output_renames_the_staged_pdf(self, client, app_module, paste, data_root, monkeypatch):
        monkeypatch.setattr(latex_compile, 'find_xelatex', lambda: 'xelatex')
        monkeypatch.setattr(latex_compile.subprocess, 'Popen', _fake_xelatex_run(True))
        ds = _upload(client, paste)
        workflow = _wf(
            [
                _node('node-1', 'upload', {'dataset_id': ds, 'row_count': 2}),
                _node(
                    'node-2',
                    'visualize',
                    {'chart_type': 'bar', 'x_field': '城市', 'y_field': '分数', 'engine': 'echarts'},
                ),
                _node('cmpB', 'compile'),
                _node('node-4', 'output', {'operation': 'save', 'format': 'pdf', 'filename': 'final.pdf'}, 'save'),
            ],
            [
                {'from': 'node-1', 'to': 'node-2'},
                {'from': 'node-2', 'to': 'cmpB'},
                {'from': 'cmpB', 'to': 'node-4'},
            ],
        )
        client.post('/api/workflow/execute', json={'workflow': workflow, 'workflow_name': 'cmppdf'})
        assert run_finished(app_module)
        exports = data_root / 'data' / 'exports'
        assert list(exports.rglob('final.pdf')), 'the output finalises the compile node’s PDF under the user name'
        assert not _staged_pdfs(exports, 'cmpB'), 'the staged file was renamed away, not copied and left behind'

    def test_both_boxes_off_is_rejected_before_the_run(self, client, app_module, paste, data_root, monkeypatch):
        monkeypatch.setattr(latex_compile, 'find_xelatex', lambda: 'xelatex')
        monkeypatch.setattr(latex_compile.subprocess, 'Popen', _fake_xelatex_run(True))
        ds = _upload(client, paste)
        workflow = _wf(
            [
                _node('node-1', 'upload', {'dataset_id': ds, 'row_count': 2}),
                _node(
                    'node-2',
                    'visualize',
                    {
                        'chart_type': 'bar',
                        'x_field': '城市',
                        'y_field': '分数',
                        'engine': 'echarts',
                        'emit_latex': False,
                        'emit_latex_table': False,
                    },
                ),
                _node('cmpC', 'compile'),
            ],
            [{'from': 'node-1', 'to': 'node-2'}, {'from': 'node-2', 'to': 'cmpC'}],
        )
        client.post('/api/workflow/execute', json={'workflow': workflow, 'workflow_name': 'bothoff'})
        assert run_finished(app_module)
        assert app_module.execution_state['outcome'] == 'rejected', 'a compile with no LaTeX is refused up front'
        assert not _staged_pdfs(data_root / 'data' / 'exports', 'cmpC')

    def test_missing_xelatex_fails_the_node_not_the_run(self, client, app_module, paste, data_root, monkeypatch):
        monkeypatch.setattr(latex_compile, 'find_xelatex', lambda: '')
        ds = _upload(client, paste)
        workflow = _wf(
            [
                _node('node-1', 'upload', {'dataset_id': ds, 'row_count': 2}),
                _node(
                    'node-2',
                    'visualize',
                    {'chart_type': 'bar', 'x_field': '城市', 'y_field': '分数', 'engine': 'echarts'},
                ),
                _node('node-3', 'output', {'operation': 'save', 'format': 'pdf', 'filename': 'no.pdf'}, 'save'),
            ],
            [{'from': 'node-1', 'to': 'node-2'}, {'from': 'node-2', 'to': 'node-3'}],
        )
        started = client.post('/api/workflow/execute', json={'workflow': workflow, 'workflow_name': 'noxel'})
        assert started.get_json()['ok'] is True, 'a missing compiler is a per-node failure, not a rejected canvas'
        assert run_finished(app_module)
        assert not (data_root / 'data' / 'exports' / 'no.pdf').exists(), 'no binary must mean no file, and no traceback'


class TestTheStagedNameBelongsToOneRun:
    def test_two_runs_stage_two_pdfs(self, client, app_module, paste, data_root, monkeypatch):
        """A per-node name alone let run B replace the file run A's ledger pointed at.

        Every canvas names its nodes ``node-1``, ``node-2``…, so ``compile-<node id>.pdf`` collided
        across canvases and across attempts. The run id now leads the name (``visualize`` prefixes
        it for the same reason), which is why two identical runs leave two files.
        """
        monkeypatch.setattr(latex_compile, 'find_xelatex', lambda: 'xelatex')
        monkeypatch.setattr(latex_compile.subprocess, 'Popen', _fake_xelatex_run(True))
        ds = _upload(client, paste)
        workflow = _wf(
            [
                _node('node-1', 'upload', {'dataset_id': ds, 'row_count': 2}),
                _node(
                    'node-2',
                    'visualize',
                    {'chart_type': 'bar', 'x_field': '城市', 'y_field': '分数', 'engine': 'echarts'},
                ),
                _node('cmpTwice', 'compile'),
            ],
            [{'from': 'node-1', 'to': 'node-2'}, {'from': 'node-2', 'to': 'cmpTwice'}],
        )
        for _attempt in range(2):
            client.post('/api/workflow/execute', json={'workflow': workflow, 'workflow_name': 'twice'})
            assert run_finished(app_module)
        assert len(_staged_pdfs(data_root / 'data' / 'exports', 'cmpTwice')) == 2


class TestZenVizLatexPdfApi:
    """The studio's LaTeX view gets a server-generated figure, never a browser-chosen document."""

    CHART = {
        'type': 'bar',
        'title': '柱',
        'headers': ['城市', '分数'],
        'rows': [['Sanya', 3], ['Haikou', 5]],
        'x_col': 0,
        'y_cols': [1],
    }

    def _fake_compile(self, monkeypatch, seen):
        import api.visualize as studio_view

        def fake(tex, out_name, export_dir):
            seen.append(tex)
            assert out_name == 'zenviz.pdf'
            path = os.path.join(export_dir, out_name)
            with open(path, 'wb') as fh:
                fh.write(b'%PDF-1.4 fake')
            return {'pdf_file': out_name, 'pdf_bytes': 14}, out_name

        monkeypatch.setattr(studio_view, 'compile_pdf', fake)

    def test_compiles_the_server_owned_figure(self, client, monkeypatch):
        seen = []
        self._fake_compile(monkeypatch, seen)
        response = client.post('/api/visualize/latex-pdf', json=self.CHART)
        assert response.status_code == 200
        body = response.get_json()
        assert body['ok'] is True
        assert base64.b64decode(body['pdf_base64']).startswith(b'%PDF')
        assert r'\documentclass' in seen[0] and 'Sanya' in seen[0]

    def test_browser_supplied_tex_is_never_compiled(self, client, monkeypatch):
        seen = []
        self._fake_compile(monkeypatch, seen)
        payload = dict(self.CHART, tex=r'\documentclass{standalone}\input{MARKER}\begin{document}x\end{document}')
        assert client.post('/api/visualize/latex-pdf', json=payload).status_code == 200
        assert 'MARKER' not in seen[0] and r'\input' not in seen[0]

    def test_unsupported_type_and_missing_data_are_named(self, client, monkeypatch):
        seen = []
        self._fake_compile(monkeypatch, seen)
        bad_type = client.post('/api/visualize/latex-pdf', json=dict(self.CHART, type='model_agreement'))
        assert bad_type.status_code == 400
        assert bad_type.get_json()['error']
        no_data = client.post('/api/visualize/latex-pdf', json={'type': 'bar', 'headers': [], 'rows': []})
        assert no_data.status_code == 400
        assert no_data.get_json()['error']
        assert seen == []
