"""Tests for the data endpoints: files in, rows out, housekeeping in between.

Everything the app can analyse enters through this door — an uploaded file,
pasted records, or the ``/api/data/datasets`` registry that keeps both
addressable after a restart. The behaviours worth pinning are the ones the
frontend depends on: an upload answers with the id plus the columns it
actually parsed (a CSV header, not a guess), the preview pages without
losing rows, and ``/api/data/clear`` never deletes a file a saved workflow
still points at.

No test here touches a network or a browser; uploads go in through the same
multipart form field the browser uses.
"""

import io
import zipfile

import pytest

pytestmark = pytest.mark.api


def _xlsx_bytes() -> bytes:
    """A real workbook in memory — the importer must read the format, not text.

    A hand-made byte string would only prove the branch was reached; a file
    openpyxl actually wrote proves a user's spreadsheet round-trips.
    """
    import pandas as pd

    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
        pd.DataFrame({'title': ['sanya', 'haikou'], 'score': [3, 5]}).to_excel(writer, index=False)
    return buffer.getvalue()


def _multi_xlsx_bytes() -> bytes:
    """A workbook with TWO sheets holding rows — the shape ``read_excel`` silently imported as
    just the first, reporting one month's table as if it were the whole file."""
    import pandas as pd

    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
        pd.DataFrame({'一月': [1, 2]}).to_excel(writer, sheet_name='Jan', index=False)
        pd.DataFrame({'二月': [3, 4]}).to_excel(writer, sheet_name='Feb', index=False)
    return buffer.getvalue()


CSV_BYTES = b'title,score,city\nsanya,3,Sanya\nhaikou,5,Haikou\nsanya,2,Sanya\n'
JSON_BYTES = b'[{"title": "sanya", "score": 3}, {"title": "haikou", "score": 5}]'
TXT_BYTES = '三亚的海非常蓝。\n第二行正文\n'.encode()
RECORDS = [{'title': 'sanya', 'score': 3}, {'title': 'haikou', 'score': 5}, {'title': 'sanya', 'score': 2}]


def _upload(client, filename: str, payload: bytes):
    """Post a file the way the browser does: multipart, field name ``file``."""
    return client.post(
        '/api/data/upload',
        data={'file': (io.BytesIO(payload), filename)},
        content_type='multipart/form-data',
    )


class TestUpload:
    @pytest.mark.parametrize(
        ('filename', 'payload', 'columns', 'row_count', 'is_txt'),
        [
            ('rows.csv', CSV_BYTES, ['title', 'score', 'city'], 3, False),
            ('rows.json', JSON_BYTES, ['title', 'score'], 2, False),
            ('notes.txt', TXT_BYTES, ['content'], 1, True),
        ],
    )
    def test_each_accepted_extension_becomes_a_registered_dataset(
        self, client, filename, payload, columns, row_count, is_txt
    ):
        response = _upload(client, filename, payload)
        body = response.get_json()
        assert response.status_code == 200
        assert body['ok'] is True
        assert body['columns'] == columns
        assert body['row_count'] == row_count
        assert body['is_txt'] is is_txt
        # The name is what the Upload node labels itself with, so it must
        # travel back with the id.
        assert body['name'] == filename
        assert body['persisted'] is True
        assert len(body['preview']) == row_count
        assert body['preview'][0].keys() <= set(columns)

    def test_uploading_the_same_rows_twice_reports_that_nothing_new_was_written(self, client):
        first = _upload(client, 'rows.csv', CSV_BYTES).get_json()
        assert first['persisted'] is True
        second = _upload(client, 'rows.csv', CSV_BYTES).get_json()
        assert second['dataset_id'] == first['dataset_id']
        assert second['persisted'] is False

    def test_a_txt_file_keeps_its_whole_text_in_one_row(self, client):
        body = client.post(
            '/api/data/upload',
            data={'file': (io.BytesIO(TXT_BYTES), 'notes.txt')},
            content_type='multipart/form-data',
        ).get_json()
        detail = client.get(f'/api/data/datasets/{body["dataset_id"]}').get_json()['dataset']
        assert detail['row_count'] == 1
        assert '三亚' in detail['preview'][0]['content']

    def test_an_excel_workbook_imports_as_a_table(self, client):
        """The format non-technical users actually have their data in.

        Before this branch an .xlsx fell through to ``read_csv`` and came back
        as one garbled column with a 200 — an import that looked successful and
        was nonsense, which is worse than a refusal.
        """
        body = _upload(client, 'sheet.xlsx', _xlsx_bytes()).get_json()
        assert body['ok'] is True
        assert body['columns'] == ['title', 'score']
        assert body['row_count'] == 2

    def test_a_workbook_that_expands_too_far_is_refused_before_it_is_read(self, client):
        """An .xlsx is a ZIP of XML, and the upload cap measures COMPRESSED bytes.

        A highly repetitive sheet compresses ~1000:1, so a 1 MB upload inflates to gigabytes inside
        openpyxl before any row limit applies — the archive's own table of contents says how big it
        really is, and it is read first (the same check the component zips get).
        """
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('xl/sharedStrings.xml', b'\0' * (300 * 1024 * 1024))
        response = _upload(client, 'bomb.xlsx', buffer.getvalue())
        assert response.status_code == 400, response.get_json()
        body = response.get_json()
        assert body['ok'] is False
        assert 'bomb.xlsx' in body['error'], 'the refusal names the file'

    def test_a_real_workbook_is_not_caught_by_the_expansion_check(self, client):
        """Positive control: the guard must not cost a normal spreadsheet."""
        body = _upload(client, 'sheet2.xlsx', _xlsx_bytes()).get_json()
        assert body['ok'] is True and body['row_count'] == 2

    def test_a_multi_sheet_workbook_is_refused_not_quietly_imported_from_one(self, client):
        """``read_excel`` defaults to sheet 0, which imported only "Jan" of a Jan/Feb/Mar
        workbook and reported its rows and columns as the whole file. A sheet choice is a choice
        of data, so it is refused by name rather than guessed."""
        response = _upload(client, 'months.xlsx', _multi_xlsx_bytes())
        assert response.status_code == 400, response.get_json()
        body = response.get_json()
        assert body['ok'] is False
        assert 'Jan' in body['error'] and 'Feb' in body['error'], 'the refusal must name both sheets'

    def test_a_tsv_is_split_on_tabs(self, client):
        body = _upload(client, 'rows.tsv', b'title\tscore\nsanya\t3\n').get_json()
        assert body['columns'] == ['title', 'score'] and body['row_count'] == 1

    def test_a_gb18030_csv_is_decoded_before_pandas_sees_it(self, client):
        """Excel's “另存为 CSV” on a Chinese Windows writes GBK, not UTF-8. The upload route
        already had a named decoder (UTF-8 then GB18030 with a mojibake check) but handed pandas
        the raw bytes, so a legitimate file was refused as unparseable."""
        raw = '标题,得分\n三亚,3\n'.encode('gb18030')
        response = _upload(client, 'gbk.csv', raw)
        body = response.get_json()
        assert response.status_code == 200, body
        assert body['columns'] == ['标题', '得分']
        assert body['preview'][0]['标题'] == '三亚'

    def test_a_comma_file_with_a_tab_inside_a_cell_stays_comma_split(self, client):
        """The regression the ``sep=None`` sniffing version introduced: one
        quoted cell containing a tab re-shaped the whole table."""
        tricky = b'title,score\n"sanya\tbeach",3\n'
        body = _upload(client, 'tricky.csv', tricky).get_json()
        assert body['columns'] == ['title', 'score']
        assert body['preview'][0]['title'] == 'sanya\tbeach'

    @pytest.mark.parametrize('filename', ['data.parquet', 'report.pdf', 'noextension', 'archive.zip'])
    def test_an_unknown_extension_is_refused_not_guessed(self, client, tmp_path, filename):
        """Refusing is honest; "parsed" as CSV is a plausible-looking wrong
        table that the rest of the workflow then analyses seriously."""
        response = _upload(client, filename, b'\x01\x02parquet-ish bytes\nnot,a,csv\n')
        assert response.status_code == 400
        assert 'csv' in response.get_json()['error'] or '.csv' in response.get_json()['error']

    def test_re_uploading_the_same_rows_reuses_one_copy(self, client):
        first = _upload(client, 'same.csv', CSV_BYTES).get_json()
        second = _upload(client, 'renamed.csv', CSV_BYTES).get_json()
        # Content-addressed: same id, and the first name is the one saved
        # workflows already know the file by.
        assert second['dataset_id'] == first['dataset_id']
        assert second['name'] == 'renamed.csv'
        listed = client.get('/api/data/datasets').get_json()['datasets']
        assert [item['dataset_id'] for item in listed] == [first['dataset_id']]

    def test_a_missing_file_is_a_bad_request(self, client):
        response = client.post('/api/data/upload', data={}, content_type='multipart/form-data')
        assert response.status_code == 400
        assert 'missing file' in response.get_json()['error']

    @pytest.mark.parametrize(
        ('filename', 'payload'),
        [
            # pandas 3 is forgiving about ragged rows but not about a quote it
            # can never close, so this is the shortest truly unreadable file.
            ('broken.csv', b'x,y\n"a,1\nb,2\n'),
            ('broken.json', b'[{"title": "unterminated'),
        ],
    )
    def test_an_unparseable_file_is_reported_not_raised(self, client, filename, payload):
        """A mis-encoded file is user input, so it must come back as a 400 the
        upload panel can read instead of an HTML 500."""
        response = _upload(client, filename, payload)
        assert response.status_code == 400
        assert 'Could not parse the file' in response.get_json()['error']


class TestDatasetRegistry:
    def test_paste_list_detail_delete_round_trip(self, client, paste):
        dataset_id = paste(RECORDS, name='hand.csv')
        assert client.get('/api/data/datasets').get_json()['datasets'][0]['dataset_id'] == dataset_id

        listed = client.get('/api/data/datasets').get_json()
        assert listed['datasets'][0]['source'] == 'paste'
        assert listed['datasets'][0]['row_count'] == 3
        assert listed['datasets'][0]['workflows'] == []
        assert set(listed['stats']) == {'datasets', 'rows', 'bytes', 'refs'}
        assert listed['stats']['datasets'] == 1

        detail = client.get(f'/api/data/datasets/{dataset_id}').get_json()
        assert detail['dataset']['name'] == 'hand.csv'
        assert sorted(detail['dataset']['columns']) == ['score', 'title']
        assert len(detail['dataset']['preview']) == 3

        assert client.delete(f'/api/data/datasets/{dataset_id}').get_json() == {
            'ok': True,
            'dataset_id': dataset_id,
        }
        assert client.get(f'/api/data/datasets/{dataset_id}').status_code == 404
        assert client.delete(f'/api/data/datasets/{dataset_id}').status_code == 404
        assert client.get('/api/data/datasets').get_json()['datasets'] == []

    def test_paste_requires_a_list_of_records(self, client):
        response = client.post('/api/data/paste', json={'data': {'title': 'not a list'}})
        assert response.status_code == 400
        assert 'data' in response.get_json()['error']

    def test_paste_of_an_empty_list_still_gets_an_identity(self, client, paste):
        """An empty table has no content to hash, so it gets a fresh id rather
        than colliding with every other empty file."""
        first = paste([], name='empty-a')
        second = paste([], name='empty-b')
        assert first != second
        detail = client.get(f'/api/data/datasets/{first}').get_json()['dataset']
        assert detail['row_count'] == 0

    def test_limit_pages_the_list_without_changing_the_stats(self, client, paste):
        paste(RECORDS, name='one.csv')
        paste([{'x': 1}] * 2, name='two.csv')
        limited = client.get('/api/data/datasets', query_string={'limit': 1}).get_json()
        assert len(limited['datasets']) == 1
        # Stats describe the whole store, not the page that was returned.
        assert limited['stats']['datasets'] == 2

    def test_download_renders_the_stored_rows_as_a_csv_file(self, client, paste):
        """A dataset is rows inside datasets.db — there is no file on disk to link to, so
        the panel's 下载 button asks the server to render one. The bytes come from the same
        writer as a canvas export, which is what keeps a formula-looking cell text."""
        dataset_id = paste([{'title': '=HYPERLINK("x")', 'score': 3}], name='sanya')
        response = client.get(f'/api/data/datasets/{dataset_id}/download')
        assert response.status_code == 200
        assert response.mimetype == 'text/csv'
        disposition = response.headers['Content-Disposition']
        assert disposition.startswith('attachment')
        assert '.csv' in disposition, 'a downloaded table must keep its extension'
        text = response.data.decode('utf-8-sig')
        header, first_row = text.splitlines()[:2]
        assert set(header.split(',')) == {'title', 'score'}, text
        assert "'=HYPERLINK" in first_row, 'a formula-shaped cell must stay text in a spreadsheet'

    def test_downloading_a_missing_dataset_answers_404_not_a_file(self, client):
        response = client.get('/api/data/datasets/nope/download')
        assert response.status_code == 404
        assert response.get_json()['ok'] is False

    def test_a_multi_selection_downloads_one_zip_of_csvs(self, client, paste):
        first = paste([{'title': 'sanya', 'score': 3}], name='first')
        second = paste([{'title': 'haikou', 'score': 5}], name='second')
        response = client.post('/api/data/datasets/download-batch', json={'ids': [first, second]})
        assert response.status_code == 200
        assert response.mimetype == 'application/zip'
        with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
            assert len(archive.namelist()) == 2
            assert any('sanya' in archive.read(name).decode('utf-8-sig') for name in archive.namelist())

    def test_an_unknown_id_refuses_the_whole_batch(self, client, paste):
        known = paste([{'x': 1}], name='known')
        response = client.post('/api/data/datasets/download-batch', json={'ids': [known, 'nope']})
        assert response.status_code == 404
        assert 'nope' in response.get_json()['error']
        assert client.post('/api/data/datasets/download-batch', json={'ids': []}).status_code == 400


class TestInspectAndPreview:
    def test_inspect_reports_shape_and_missing_values(self, client, paste):
        dataset_id = paste(
            [
                {'title': 'sanya', 'score': 3, 'city': 'Sanya'},
                {'title': 'haikou', 'score': None, 'city': 'Haikou'},
                {'title': 'sanya', 'score': 3, 'city': 'Sanya'},
            ],
            name='inspect.csv',
        )
        report = client.post('/api/data/inspect', json={'dataset_id': dataset_id}).get_json()['report']
        assert report['rows'] == 3
        assert sorted(report['columns']) == ['city', 'score', 'title']
        assert set(report['dtypes']) == set(report['columns'])
        assert report['null_counts']['score'] == 1
        assert report['duplicate_rows'] == 1

    def test_preview_pages_without_losing_or_doubling_rows(self, client, paste):
        dataset_id = paste([{'n': i} for i in range(5)], name='pages.csv')
        first = client.post('/api/data/preview', json={'dataset_id': dataset_id, 'limit': 2}).get_json()
        assert first['total_rows'] == 5
        assert [row['n'] for row in first['rows']] == [0, 1]
        assert first['offset'] == 0 and first['limit'] == 2

        middle = client.post('/api/data/preview', json={'dataset_id': dataset_id, 'limit': 2, 'offset': 2}).get_json()
        assert [row['n'] for row in middle['rows']] == [2, 3]

        past_end = client.post(
            '/api/data/preview', json={'dataset_id': dataset_id, 'limit': 2, 'offset': 40}
        ).get_json()
        assert past_end['rows'] == []
        # Paging past the end still reports the real total, so the UI can stop.
        assert past_end['total_rows'] == 5
        assert past_end['columns'] == first['columns']

    def test_preview_bounds_the_page_size(self, client, paste):
        dataset_id = paste([{'n': i} for i in range(3)], name='small.csv')
        body = client.post('/api/data/preview', json={'dataset_id': dataset_id, 'limit': 99999}).get_json()
        assert body['limit'] == 500
        assert len(body['rows']) == 3
        default = client.post('/api/data/preview', json={'dataset_id': dataset_id}).get_json()
        assert default['limit'] == 50 and default['offset'] == 0

    @pytest.mark.parametrize('path', ['/api/data/inspect', '/api/data/preview'])
    def test_unknown_dataset_ids_are_answered_with_400(self, client, path):
        response = client.post(path, json={'dataset_id': 'no-such-dataset'})
        assert response.status_code == 400
        assert 'Unknown dataset_id' in response.get_json()['error']

    @pytest.mark.parametrize('payload', [{}, {'node_id': 'node-9'}])
    def test_requests_without_any_resolvable_source_are_answered_with_400(self, client, payload):
        response = client.post('/api/data/preview', json=payload)
        assert response.status_code == 400
        assert response.get_json()['ok'] is False


class TestRecordedRowsIdentity:
    """A preview of a node that is not live any more reads the rows that run
    filed away — by workflow, never by node id alone.

    ``node-2`` exists on every canvas ever drawn. After a restart the in-memory
    results are gone, and the only thing left to ask with is the name the run was
    recorded under; guessing on a bare id has shown one workflow's table inside
    another one's node.
    """

    @pytest.fixture
    def two_runs(self, app_module):
        store = app_module._RUN_STORE
        for run_id, name, value in (('runA', '甲流程', '来自甲'), ('runB', '乙流程', '来自乙')):
            store.start_run(run_id, name, f'fp-{run_id}')
            store.begin_node(run_id, 'node-2', 'process', title='处理', fingerprint=f'n2-{run_id}')
            store.replace_rows(run_id, 'node-2', [{'值': value}])
            store.finish_run(run_id, 'completed')
        return store

    def test_a_bare_node_id_is_not_an_identity_after_a_restart(self, client, app_module, two_runs):
        assert app_module.execution_state['fingerprint'] == ''
        body = client.post('/api/data/preview', json={'node_id': 'node-2'}).get_json()
        assert body['ok'] is False, "no guess may be presented as this node's data"
        assert body['code'] == 'no_run_data', "the browser keys its friendly 'run once first' note on this code"
        assert 'node-2' in body['error']

    def test_the_named_workflow_is_the_one_whose_rows_come_back(self, client, two_runs):
        rows = client.post('/api/data/preview', json={'node_id': 'node-2', 'workflow_name': '乙流程'}).get_json()
        assert rows['ok'] is True
        assert [r['值'] for r in rows['rows']] == ['来自乙']

    def test_the_last_run_of_this_process_still_answers_unnamed(self, client, app_module, two_runs):
        """The ambient identity is enough while the server has just run it — the
        canvas that pressed Run does not have to repeat itself."""
        app_module.execution_state['fingerprint'] = 'fp-runA'
        app_module.execution_state['workflow_name'] = '甲流程'
        rows = client.post('/api/data/preview', json={'node_id': 'node-2'}).get_json()
        assert [r['值'] for r in rows['rows']] == ['来自甲']

    def test_a_requested_name_beats_whatever_was_run_last(self, client, app_module, two_runs):
        """Open 乙 and preview while 甲 is still the last run of this process:
        the answer must follow the canvas on screen, not the older one."""
        app_module.execution_state['fingerprint'] = 'fp-runA'
        app_module.execution_state['workflow_name'] = '甲流程'
        rows = client.post('/api/data/preview', json={'node_id': 'node-2', 'workflow_name': '乙流程'}).get_json()
        assert [r['值'] for r in rows['rows']] == ['来自乙']


class TestClear:
    def test_clear_drops_orphans_but_keeps_files_a_workflow_still_reads(self, client, app_module, paste):
        orphan = paste([{'a': 1}], name='orphan.csv')
        wanted = paste([{'b': 2}], name='wanted.csv')
        upload_node = {'id': 'node-1', 'type': 'upload', 'params': {'dataset_id': wanted, 'row_count': 1}}
        workflow = {'nodes': [upload_node], 'connections': [], 'settings': {'mode': 'serial'}}
        assert client.post('/api/workflow/save', json={'name': 'clear-test', 'workflow': workflow}).status_code == 200

        # Back-date both files: housekeeping only ever removes old ones.
        app_module._DATASET_STORE._execute("UPDATE datasets SET last_used_at = '2000-01-01T00:00:00'")

        body = client.post('/api/data/clear', json={}).get_json()
        assert body == {'ok': True, 'removed': 1, 'kept': 1}
        remaining = client.get('/api/data/datasets').get_json()['datasets']
        assert [item['dataset_id'] for item in remaining] == [wanted]
        assert remaining[0]['workflows'] == ['clear-test']
        assert client.get(f'/api/data/datasets/{orphan}').status_code == 404
        assert client.get(f'/api/data/datasets/{wanted}').status_code == 200

    @pytest.mark.parametrize('wanted', ['all', 'query'])
    def test_an_explicit_wipe_takes_referenced_files_too(self, client, app_module, paste, wanted):
        """Both spellings, because the panel and a hand-typed call are not the same caller.

        The browser's 清空 sends a real JSON ``true``; a route that compared against the text
        ``'1'`` would answer that click with the *orphan* sweep instead — and then reload a panel
        that still holds every file, having reported a wipe that never happened.
        """
        paste([{'a': 1}], name='still-referenced.csv')
        upload_node = {'id': 'node-1', 'type': 'upload', 'params': {'dataset_id': 'whatever', 'row_count': 1}}
        workflow = {'nodes': [upload_node], 'connections': [], 'settings': {'mode': 'serial'}}
        client.post('/api/workflow/save', json={'name': 'wipe-test', 'workflow': workflow})
        if wanted == 'all':
            response = client.post('/api/data/clear', json={'all': True, 'confirm': True})
        else:
            response = client.post('/api/data/clear?all=1', json={'confirm': True})
        assert response.get_json() == {
            'ok': True,
            'removed': 1,
            'orphans': 0,
        }
        assert app_module._DATASET_STORE.stats() == {'datasets': 0, 'rows': 0, 'bytes': 0, 'refs': 0}

    def test_a_full_wipe_needs_an_explicit_confirm(self, client, app_module, paste):
        """A body without ``confirm: true`` must NOT empty the store — the same line
        ``exports_clear`` / ``history_clear`` hold, so a stray or cross-origin POST cannot
        wipe every saved dataset."""
        ds = paste([{'a': 1}], name='keep-me.csv')
        response = client.post('/api/data/clear', json={'all': True})
        assert response.status_code == 400
        assert response.get_json()['ok'] is False
        assert app_module._DATASET_STORE.exists(ds), 'a refused wipe must not delete anything'

    def test_a_full_wipe_is_refused_while_a_run_is_live(self, client, app_module, paste, monkeypatch):
        """A running node may be reading one of these datasets, so the wipe waits for the run
        the same way the export wipe waits for its part files."""
        ds = paste([{'a': 1}], name='in-use.csv')
        monkeypatch.setattr('api.data.any_run_live', lambda: True)
        response = client.post('/api/data/clear', json={'all': True, 'confirm': True})
        assert response.status_code == 409
        assert response.get_json()['ok'] is False
        assert app_module._DATASET_STORE.exists(ds), 'a busy refusal must keep the store whole'

    def test_the_orphan_sweep_needs_neither_confirm_nor_an_idle_server(self, client, app_module, paste):
        """The default (no ``all``) is the non-destructive sweep the boot fires with an empty
        body; it must keep working and must not inherit the wipe's two gates."""
        paste([{'a': 1}], name='orphan.csv')
        response = client.post('/api/data/clear', json={})
        assert response.status_code == 200
        assert response.get_json()['ok'] is True

    def test_an_orphan_sweep_that_took_nothing_prints_nothing(self, client, caplog):
        """One line per PAGE LOAD, not per event: the app boot fires this sweep every time a
        tab opens (app.js), so an unconditional sentence here is console noise by construction.
        Measured on the CI runner, where it put eighty “清理孤立文件 0 个” rows into the run
        console and buried the console test's own three lines under them. The automatic sweep
        (`services/runs/housekeeping.py`) already keeps to silence when nothing went."""
        from i18n import t

        with caplog.at_level('INFO'):
            assert client.post('/api/data/clear', json={}).get_json() == {'ok': True, 'removed': 0, 'kept': 0}
        empty = t('ds.purge_result', n=0, kept=0)
        printed = [rec.getMessage() for rec in caplog.records if empty in rec.getMessage()]
        assert not printed, f'a sweep that deleted nothing still printed {len(printed)} console lines'

    def test_an_orphan_sweep_that_took_something_still_names_the_count(self, client, app_module, paste, caplog):
        """Silence is for the empty case only — a sweep that deleted files must say how many,
        or the one line that matters is the one that got optimised away."""
        from i18n import t

        paste([{'a': 1}], name='orphan.csv')
        app_module._DATASET_STORE._execute("UPDATE datasets SET last_used_at = '2000-01-01T00:00:00'")
        with caplog.at_level('INFO'):
            body = client.post('/api/data/clear', json={}).get_json()
        assert body['removed'] == 1, body
        expected = t('ds.purge_result', n=1, kept=0)
        assert any(expected in rec.getMessage() for rec in caplog.records), (
            f'the sweep that deleted one file said nothing: {[r.getMessage() for r in caplog.records]}'
        )


class TestDatasetRename:
    """The name is the only thing in a dataset list a user can recognise — the
    id is a content hash — so relabelling is the difference between a file being
    findable and being identifiable by row count.
    """

    def test_renaming_updates_the_list_and_keeps_the_id(self, client):
        did = _upload(client, 'orders.csv', CSV_BYTES).get_json()['dataset_id']
        body = client.post(f'/api/data/datasets/{did}/rename', json={'name': '三亚订单-9月'}).get_json()
        assert body['ok'] is True and body['name'] == '三亚订单-9月'
        listed = client.get('/api/data/datasets').get_json()['datasets']
        assert [item['name'] for item in listed if item['dataset_id'] == did] == ['三亚订单-9月']
        # The rows are untouched: a rename is a label, not a re-hash.
        detail = client.get(f'/api/data/datasets/{did}').get_json()['dataset']
        assert detail['row_count'] == 3

    def test_a_name_with_path_characters_is_cleaned_not_stored_raw(self, client):
        did = _upload(client, 'orders.csv', CSV_BYTES).get_json()['dataset_id']
        body = client.post(f'/api/data/datasets/{did}/rename', json={'name': '../../etc/passwd'}).get_json()
        assert body['ok'] is True
        assert body['name'] and '\\' not in body['name'] and '/' not in body['name']

    def test_a_name_that_reduces_to_nothing_is_refused(self, client):
        """A nameless row cannot be clicked or found, so this is a 400 — not a
        silent success that leaves the list with a blank line."""
        did = _upload(client, 'orders.csv', CSV_BYTES).get_json()['dataset_id']
        for bad in ('', '   ', '...', '..'):
            response = client.post(f'/api/data/datasets/{did}/rename', json={'name': bad})
            assert response.status_code == 400, bad
            assert response.get_json()['ok'] is False
        for bad in (7, None, {'a': 1}):
            assert client.post(f'/api/data/datasets/{did}/rename', json={'name': bad}).status_code == 400
        # A separator is not refused but replaced: '/' sanitises to '_', which is
        # an ugly-but-usable label rather than an empty row.
        assert client.post(f'/api/data/datasets/{did}/rename', json={'name': '/'}).status_code == 200
        assert client.get('/api/data/datasets').get_json()['datasets'][0]['name'] == '_'

    def test_renaming_a_missing_dataset_is_a_404(self, client):
        assert client.post('/api/data/datasets/nope000/rename', json={'name': 'x'}).status_code == 404

    def test_two_files_can_share_a_label(self, client):
        """Identity is content, so a name is not a key.

        Refusing a duplicate label would make renaming feel broken for no
        protective reason; the list still separates the two rows by id, and each
        keeps its own rows.
        """
        kept = _upload(client, 'first.csv', CSV_BYTES).get_json()['dataset_id']
        other = _upload(client, 'other.tsv', b'title\tscore\nsanya\t3\n').get_json()['dataset_id']
        assert kept != other
        for did in (kept, other):
            assert client.post(f'/api/data/datasets/{did}/rename', json={'name': '同一个名字'}).status_code == 200
        listed = client.get('/api/data/datasets').get_json()['datasets']
        named = [item for item in listed if item['name'] == '同一个名字']
        assert {item['dataset_id'] for item in named} == {kept, other}
        assert {item['row_count'] for item in named} == {3, 1}

    def test_renaming_survives_a_reload_of_the_workflow_that_reads_it(self, client):
        """A workflow's Upload node remembers the file by id, and shows it by
        name — after a rename the id must be unchanged and the label updated,
        or the rename would have silently broken the binding it displays."""
        did = _upload(client, 'orders.csv', CSV_BYTES).get_json()['dataset_id']
        workflow = {'nodes': [{'id': 'u1', 'type': 'upload', 'params': {'dataset_id': did}}], 'connections': []}
        client.post('/api/workflow/save', json={'name': 'reader', 'workflow': workflow})
        client.get('/api/workflow/load', query_string={'name': 'reader'})
        client.post(f'/api/data/datasets/{did}/rename', json={'name': '九月订单'})
        entry = client.get('/api/workflow/load', query_string={'name': 'reader'}).get_json()['datasets'][0]
        assert entry['dataset_id'] == did and entry['missing'] is False
        assert client.get(f'/api/data/datasets/{did}').get_json()['dataset']['name'] == '九月订单'


class TestDatasetDeletionGuards:
    def test_a_file_a_saved_workflow_reads_is_not_deleted_quietly(self, client):
        did = _upload(client, 'orders.csv', CSV_BYTES).get_json()['dataset_id']
        workflow = {'nodes': [{'id': 'u1', 'type': 'upload', 'params': {'dataset_id': did}}], 'connections': []}
        client.post('/api/workflow/save', json={'name': 'reader', 'workflow': workflow})
        client.get('/api/workflow/load', query_string={'name': 'reader'})

        response = client.delete(f'/api/data/datasets/{did}')
        assert response.status_code == 409
        body = response.get_json()
        assert body['ok'] is False and body['workflows'] == ['reader']
        assert 'reader' in body['error'], 'the refusal must name the workflow at fault'
        assert client.get(f'/api/data/datasets/{did}').get_json()['dataset']

    def test_force_overrides_the_guard_because_the_user_asked_twice(self, client):
        did = _upload(client, 'orders.csv', CSV_BYTES).get_json()['dataset_id']
        client.post(
            '/api/workflow/save',
            json={
                'name': 'reader',
                'workflow': {
                    'nodes': [{'id': 'u1', 'type': 'upload', 'params': {'dataset_id': did}}],
                    'connections': [],
                },
            },
        )
        client.get('/api/workflow/load', query_string={'name': 'reader'})
        assert client.delete(f'/api/data/datasets/{did}').status_code == 409
        assert client.delete(f'/api/data/datasets/{did}?force=1').get_json()['ok'] is True

    def test_an_unreferenced_file_deletes_normally(self, client):
        did = _upload(client, 'loose.csv', CSV_BYTES).get_json()['dataset_id']
        assert client.delete(f'/api/data/datasets/{did}').get_json()['ok'] is True
        assert client.get(f'/api/data/datasets/{did}').status_code == 404


class TestDiff:
    """POST /api/data/diff — each side is a resolver payload; inline ``data`` keeps
    the tests deterministic without registering a file."""

    def _diff(self, client, a, b, **extra):
        body = {'a': {'data': a}, 'b': {'data': b}, **extra}
        response = client.post('/api/data/diff', json=body)
        return response, response.get_json()

    def test_two_identical_tables_report_no_change(self, client):
        rows = [{'id': 1, 'text': 'a'}, {'id': 2, 'text': 'b'}]
        response, body = self._diff(client, rows, list(rows))
        assert response.status_code == 200
        d = body['diff']
        assert d['added_count'] == 0 and d['removed_count'] == 0
        assert d['row_delta'] == 0
        assert d['columns_common'] == ['id', 'text']

    def test_added_and_removed_rows_are_counted_with_multiplicity(self, client):
        a = [{'x': 1}, {'x': 2}, {'x': 2}]
        b = [{'x': 2}, {'x': 3}, {'x': 3}]
        _, body = self._diff(client, a, b)
        d = body['diff']
        # a holds an unmatched '1' and a second '2' that b does not; b holds two '3'.
        assert d['added_count'] == 2
        assert d['removed_count'] == 2
        assert {r['x'] for r in d['added']} == {3}
        assert {r['x'] for r in d['removed']} == {1, 2}

    def test_a_column_present_only_in_b_is_listed_as_added(self, client):
        _, body = self._diff(client, [{'id': 1}], [{'id': 1, 'score': 9}])
        d = body['diff']
        assert d['columns_added'] == ['score']
        assert d['columns_removed'] == []

    def test_changed_rows_need_an_explicit_unique_key(self, client):
        a = [{'id': 1, 'v': 'x'}, {'id': 2, 'v': 'y'}]
        b = [{'id': 1, 'v': 'X'}, {'id': 2, 'v': 'y'}]
        _, body = self._diff(client, a, b, key='id')
        d = body['diff']
        assert d['key_used'] == 'id'
        assert d['changed_count'] == 1
        assert d['changed'][0]['key'] == 1
        assert d['changed'][0]['a']['v'] == 'x' and d['changed'][0]['b']['v'] == 'X'

    def test_a_key_that_is_not_shared_is_refused_by_name_not_guessed(self, client):
        _, body = self._diff(client, [{'id': 1}], [{'name': 'a'}], key='id')
        d = body['diff']
        assert 'key_error' in d
        assert 'id' in d['key_error']

    def test_a_non_object_side_is_a_400(self, client):
        response = client.post('/api/data/diff', json={'a': 5, 'b': {'data': []}})
        assert response.status_code == 400
