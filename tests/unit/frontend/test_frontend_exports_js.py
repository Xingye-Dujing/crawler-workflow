"""Behaviour tests for the export-artefact panel (workflow.js exportsManager).

Runs the real workflow.js in node (tests/frontend/harness_exports.mjs) against a
fixture payload, because this panel is the one place a filename is both displayed
and handed back to the server — a quoting mistake is not a cosmetic bug there, it
is a request for a different file.

Pinned:
* a non-downloadable entry (a ``.py`` in the export folder) gets NO download
  button, so the UI rule and ``/api/exports/download`` agree;
* a generated report gets 查看 instead, because ``/api/report/view`` is the only
  door an HTML file in that folder can come through;
* a name with a quote or a backslash survives both the HTML attribute and the JS
  string literal the panel embeds it in;
* sizes read as B/KB/MB and the header total is directory-wide, not page-wide;
* an empty folder renders the empty state, not an error;
* the 生成报告 dialog's three outcomes build two different payloads and, when
  cancelled, send nothing at all.
"""

import json
import shutil
from pathlib import Path

import pytest
from node_runner import run_node

REPO = Path(__file__).resolve().parents[3]
HARNESS = Path(__file__).resolve().parents[2] / 'frontend' / 'harness_exports.mjs'
WORKFLOW_JS = REPO / 'backend' / 'static' / 'js' / 'workflow.js'

pytestmark = [pytest.mark.unit, pytest.mark.skipif(shutil.which('node') is None, reason='node not on PATH')]

PAYLOAD = {
    'ok': True,
    'files': 4,
    'bytes': 6000,
    'exports': [
        {'name': "it's.csv", 'kind': 'csv', 'size': 2048, 'mtime': 1700000000, 'downloadable': True},
        {'name': 'a.part000.csv', 'kind': 'csv', 'size': 1024, 'mtime': 1699999000, 'downloadable': True},
        {'name': 'back\\slash.json', 'kind': 'json', 'size': 512, 'mtime': 1700000100, 'downloadable': True},
        {'name': 'script.py', 'kind': 'other', 'size': 4096, 'mtime': 1700000200, 'downloadable': False},
        {'name': 'report-季度.html', 'kind': 'report', 'size': 9000, 'mtime': 1700000300, 'downloadable': False},
    ],
    # The run→files ledger the smart-clear selectors read.
    'ledger': [
        {
            'run_id': 'r1',
            'workflow_name': '热门榜',
            'started_at': '2026-10-09T10:00:00',
            'status': 'completed',
            'node_ids': ['node-2'],
            'files': [
                {'name': 'a.part001.csv', 'kind': 'part', 'node_id': 'node-2'},
                {'name': 'a.part002.csv', 'kind': 'part', 'node_id': 'node-2'},
                {'name': 'a.csv', 'kind': 'merged', 'node_id': 'node-2'},
            ],
        },
        {
            'run_id': 'r-merged',
            'workflow_name': '仅合并',
            'started_at': '2026-10-08T09:00:00',
            'status': 'completed',
            'node_ids': ['node-9'],
            'files': [{'name': 'b.csv', 'kind': 'merged', 'node_id': 'node-9'}],
        },
    ],
}


@pytest.fixture(scope='module')
def results(tmp_path_factory):
    tmp = tmp_path_factory.mktemp('exports')
    (tmp / 'payload.json').write_text(json.dumps(PAYLOAD), encoding='utf-8')
    proc = run_node(str(HARNESS), str(WORKFLOW_JS), str(tmp / 'payload.json'))
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


class TestExportRows:
    def test_every_row_is_rendered(self, results):
        # one header row, one folder row, plus one per file
        assert results['rows'] == len(PAYLOAD['exports']) + 2

    def test_a_non_downloadable_file_gets_no_download_button(self, results):
        assert results['downloads'] == 3, 'only the three downloadable rows (two csv + one shard) offer a download'
        assert results['deletes'] == 5, 'every row may still be deleted'
        assert results['clearPartsBtns'] == 1, 'only the .partNNN row offers a shard-batch clear'
        assert 'script.py' in results['html']

    def test_kinds_are_translated_not_raw_machine_tokens(self, results):
        assert '<td>CSV</td>' in results['html'], 'a csv row shows the translated kind'
        assert '<td>Other</td>' in results['html'], 'the other kind is translated too'
        assert '<td>Run</td>' in results['html'], 'the folder kind is translated too'

    def test_a_filename_is_escaped_for_display(self, results):
        """A crafted file name is the injection point here, so the cell must show
        the entity, not the raw quote — and the display copy must be escaped
        independently of the quoted copy embedded in the handler."""
        assert '&lt;' not in results['html']
        assert 'it&#39;s.csv' in results['html'], 'display text must be HTML-escaped'
        assert "onclick=\"exportsManager.download('it\\'s.csv')" in results['html'], 'handler keeps the JS-escaped name'

    def test_quoting_survives_the_inline_handler(self, results):
        """The handler is a JS string inside an HTML attribute: a quote or a
        backslash that is not doubled terminates the call early and turns the
        button into a request for the wrong file."""
        assert results['quoted'] == ["it\\'s.csv", 'back\\\\slash.csv', 'a&quot;b.csv'], (
            'the third is the attribute half of the job: a raw " closes the onclick'
        )

    def test_sizes_are_human_readable(self, results):
        assert results['size'] == ['0 B', '999 B', '2.0 KB', '5.0 MB']

    def test_the_header_counts_the_directory_not_the_page(self, results):
        assert '4 file(s)' in results['html'] and '5.9 KB' in results['html']

    def test_the_totals_close_the_list_rather_than_head_it(self, results):
        """The line counts the whole folder, so it reads as a summary of the table — under
        it. Placed above, it is a heading over a row and gets read as that row's figures."""
        html = results['html']
        assert html.index('</table>') < html.index('exports-summary'), 'the summary must follow the table'
        assert html.rstrip().endswith('</div>'), 'and it must be the last thing the panel renders'

    def test_an_empty_folder_is_empty_not_broken(self, results):
        assert results['empty'] == '<div class="runs-mgr-empty">EMPTY</div>'

    def test_the_download_link_url_encodes_the_name(self, results):
        assert results['dlHref'] == "/api/exports/download?name=ENC(it's.csv)"


class TestDeleteDialog:
    """Deleting a file is confirmed by the app's dialog, not by the browser's.

    The three destructive buttons in this app used to answer `window.confirm`, which
    cannot follow the interface language, cannot be styled with the page, and hands back
    a bare true/false that says nothing about what is about to be lost.
    """

    def test_canceling_asks_and_sends_nothing(self, results):
        assert results['cancelledPosts'] == [], 'a closed dialog must not delete the file'
        assert results['cancelledDialog'] == [['CANCEL', None, False], ['Delete', 'go', False]]

    def test_the_confirmation_names_the_action_it_is_asked_about(self, results):
        """The button says 删除, not 确认: an irreversible row action should be readable
        as itself, which is the thing a native confirm dialog cannot do."""
        assert [label for label, _value, _wi in results['deletedDialog']] == ['CANCEL', 'Delete']

    def test_confirming_deletes_exactly_that_file(self, results):
        assert len(results['deletedPosts']) == 1, results['deletedPosts']
        post = results['deletedPosts'][0]
        assert post['url'] == '/api/exports/delete'
        assert post['body'] == {'name': 'ok.csv'}


class TestReportRow:
    def test_a_report_is_offered_as_a_view_and_never_as_a_download(self, results):
        """The file is .html, and the download route refuses that extension on
        purpose — so a download button on this row would be a dead end the panel
        made with its own hands."""
        assert results['views'] == 1
        assert "exportsManager.view('report-季度.html')" in results['html']
        assert "exportsManager.download('report-季度.html')" not in results['html']


class TestReportButton:
    def test_the_dialog_offers_a_form_and_remembers_the_typed_title(self, results):
        first = results['dialogs'][0]
        assert first['hasInput'] is True
        # Four outcomes: cancel, plain, plain-with-AI and the paper document. Every creating
        # button collects the form; cancel throws it away. (The Chrome-printed PDF went with its
        # route; paper output is the LaTeX button only.)
        assert first['buttons'] == [
            ['CANCEL', None, False],
            ['CREATE-AI', 'ai', True],
            ['CREATE', 'go', True],
            ['PAPER', 'latex', True],
        ]
        assert first['toggles'] == ['rpt-sec-charts', 'rpt-sec-tables', 'rpt-sec-facts', 'rpt-img-0']
        assert first['fields'] == ['rpt-rows']

    def test_creating_from_the_page_sends_the_canvas_titles_and_the_chosen_options(self, results):
        body = results['posts'][0]['body']
        assert body['title'] == '季度报告', 'the typed title must be trimmed and sent'
        assert body['include_conclusion'] is True
        assert 'run_id' not in body
        # A node with no title of its own travels as its id, which is the only
        # name the backend has for it.
        assert body['nodes'] == [{'id': 'node-1', 'title': '数据源'}, {'id': 'node-2', 'title': 'node-2'}]
        # Every switch on, the typed row cap, and the one studio picture ticked.
        assert body['options'] == {
            'show_charts': True,
            'show_tables': True,
            'show_facts': True,
            'max_rows': 12,
            'images': ['scatter-abc.png'],
        }

    def test_a_toggle_left_off_reaches_the_server_off(self, results):
        body = results['posts'][1]['body']
        assert body['run_id'] == 'run-7'
        assert 'nodes' not in body, 'a stored run must not be described by this canvas'
        assert body['include_conclusion'] is False
        assert body['title'] == '', 'an empty title lets the server name it after the workflow'
        # Charts were unticked and the studio picture was deselected on this call.
        assert body['options']['show_charts'] is False
        assert body['options']['show_tables'] is True
        assert body['options']['max_rows'] == 30
        assert body['options']['images'] == []

    def test_a_dialog_that_names_no_switch_still_builds_a_full_report(self, results):
        """A collect button answered without toggle/field state must default to
        the whole document — a report that lost its tables to a missing checkbox
        would read as a bug, not as a choice."""
        body = results['posts'][2]['body']
        assert body['title'] == 'minimal'
        assert body['options']['show_charts'] is True
        assert body['options']['show_tables'] is True
        assert body['options']['show_facts'] is True
        # No row cap was given, so the server keeps its own default.
        assert 'max_rows' not in body['options']
        # The only studio picture is checked by default.
        assert body['options']['images'] == ['scatter-abc.png']
        # Every one of the three answers opened the HTML it had just written.
        assert results['opens'][:3] == ['/api/report/view?name=ENC(report-x.html)'] * 3

    def test_the_report_dialog_offers_html_and_the_latex_paper_only(self, results):
        """PDF used to be a fourth button that printed the HTML with Chrome; that route is gone,
        so the dialog must not promise it — paper output comes from the LaTeX button alone."""
        first = results['dialogs'][0]
        assert [button[1] for button in first['buttons']] == [None, 'ai', 'go', 'latex']

    def test_the_paper_button_asks_for_a_run_id_and_nothing_else(self, results):
        """The document is assembled server-side from the LaTeX this run already filed, so the
        browser sends an address, not contents. A posted LaTeX source would hand xelatex a route for
        reading files nobody asked it to open — and the toggles and row cap belong to the HTML
        report, not to this one."""
        assert [(p['url'], sorted(p['keys'])) for p in results['paper']] == [
            ('/api/report/latex', ['run_id', 'title'])
        ], results['paper']
        assert results['paper'][0]['body'] == {'run_id': 'run-9', 'title': '论文标题'}, 'the title is trimmed'

    def test_the_paper_button_without_a_finished_run_says_so_and_asks_nothing(self, results):
        assert results['paperPostsWithoutRun'] == 1, 'only the run-addressed call went out'
        assert results['paperToastWithoutRun'] == 'NO-RUN'
        assert results['paperOpened'] == [], 'nothing was opened for a document that does not exist'

    def test_the_request_language_travels_as_every_other_call_does(self, results):
        for post in results['posts']:
            assert post['method'] == 'POST'
            assert post['lang'] == 'en', 'the header carries the language on every call'
        for post in results['posts']:
            if post['url'] == '/api/report/generate':
                assert post['body']['lang'] == 'en', 'and the body repeats it, as the report route reads it there'

    def test_cancel_requests_nothing(self, results):
        # Three create outcomes each hit generate, one assembled the paper document.
        assert len(results['posts']) == 4, 'the cancelled dialog must not have POSTed'
        assert len(results['dialogs']) == 6

    def test_a_written_report_is_opened_and_the_panel_refreshed(self, results):
        # Two plain creates, the AI one, then the paper document: a working toast that outlives a
        # compile, the finished name, and the download.
        assert results['toasts'] == [
            'DONE',
            'DONE',
            'DONE',
            'WORKING',
            'PAPERDONE: report-x.pdf',
            'NO-RUN',
        ]


class TestSmartClear:
    """智能清除: a ledger-driven run picker, then a confirm — and a node picker for shards.

    These two are the only destructive bulk actions scoped by WHO wrote a file rather than by
    what the folder happens to contain, so what is pinned here is which endpoint gets which body,
    that a cancel sends nothing, that the shard list only offers nodes that actually left shards,
    and that the selects are real ``<select>`` fields (the run/node identity must be data, never a
    string the panel re-escapes into an inline handler).
    """

    def test_clear_a_run_posts_clear_run_after_a_confirm(self, results):
        dialogs = results['smartRunDialogs']
        assert len(dialogs) == 2, 'pick the run, then a second dialog confirms'
        run_field = dialogs[0]['fields'][0]
        assert run_field['type'] == 'select', 'the run picker is a dropdown, not a text field'
        assert 'r1' in run_field['options']
        assert ['go', True] in dialogs[0]['buttons'], 'the Next button collects the select'
        assert dialogs[1]['fields'] == [], 'the confirm dialog has no field, only yes/no'
        posts = results['smartRunPosts']
        assert len(posts) == 1, 'a confirmed clear sends exactly one POST'
        assert posts[0]['url'] == '/api/exports/clear-run'
        assert posts[0]['body'] == {'run_id': 'r1', 'confirm': True}

    def test_cancelling_the_confirm_sends_nothing(self, results):
        # The run was picked, but the final yes/no was dismissed → no destructive POST.
        assert results['smartRunCancelPosts'] == []

    def test_clear_shards_scopes_to_one_node_of_one_run(self, results):
        dialogs = results['smartPartsDialogs']
        assert len(dialogs) == 2, 'pick the run, then pick the node (that dialog is the confirm)'
        node_field = dialogs[1]['fields'][0]
        assert node_field['id'] == 'scp-node' and node_field['type'] == 'select'
        # Only node-2 left shards in r1; a node whose parts were merged away must not be offered.
        assert node_field['options'] == ['node-2']
        posts = results['smartPartsPosts']
        assert len(posts) == 1
        assert posts[0]['url'] == '/api/exports/clear-run-parts'
        assert posts[0]['body'] == {'run_id': 'r1', 'node_id': 'node-2', 'confirm': True}

    def test_a_run_with_no_shards_is_named_not_offered(self, results):
        # r-merged wrote only a merged file: smart clear says so, shows no dead node list, sends nothing.
        assert results['noPartsPosts'] == []
        assert any('noParts' in toast for toast in results['noPartsToasts']), results['noPartsToasts']


class TestClearNameBatch:
    """The shard row's 清除该批分片 button. It asks first (so a cancel posts nothing), and on confirm
    POSTs exactly the clicked name + confirm — the server does the batch lookup."""

    def test_a_cancel_posts_nothing(self, results):
        assert results['clearNameCancelled'] == 0, 'a cancelled batch clear must send no request'

    def test_confirming_clears_that_batch_by_name(self, results):
        confirmed = results['clearNameConfirmed']
        assert confirmed['url'] == ['/api/exports/clear-name'], confirmed['url']
        assert confirmed['body'] == {'name': 'a.part000.csv', 'confirm': True}, confirmed['body']

    def test_the_toast_reports_the_batch_was_cleared(self, results):
        # The harness I18n returns the catalogue key, so the toast names the success message;
        # the removed/kept counts themselves are pinned in the backend API test.
        toasts = results['clearNameConfirmed']['toasts']
        assert 'exportsMgr.clearNameDone' in toasts, toasts
