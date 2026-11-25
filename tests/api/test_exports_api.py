"""Tests for the export-artefact endpoints: /api/exports/tree|download|delete|clear.

The service module owns the path rules; what these tests pin is the HTTP
contract on top of them — a traversal name must answer 404 rather than 500 or
(worse) the file, a request without a ``name`` must be a 400 the caller can fix,
the listing must survive a directory that does not exist yet, because a fresh
install has no exports and an empty panel is the correct answer there, and the
bulk 清空 must reach nothing the single-file button could not have reached.

``Config.EXPORT_DIR`` is repointed at a temp directory per test by the session
fixture, so nothing here can touch the user's real ``data/exports``.
"""

import os
import time

import pytest

from i18n import t

pytestmark = pytest.mark.api


@pytest.fixture
def export_dir(tmp_path, monkeypatch):
    import app as app_module

    directory = tmp_path / 'exports'
    directory.mkdir()
    (directory / 'run-a.csv').write_text('标题,正文\n三亚,攻略\n', encoding='utf-8')
    (directory / 'script.py').write_text('print(1)', encoding='utf-8')
    (tmp_path / 'outside.csv').write_text('secret\n', encoding='utf-8')
    os.utime(directory / 'run-a.csv', (time.time() + 30, time.time() + 30))
    monkeypatch.setattr(app_module.Config, 'EXPORT_DIR', str(directory))
    return str(directory)


def _tree_names(client) -> set[str]:
    body = client.get('/api/exports/tree').get_json()
    return {row['name'] for group in body['groups'] for row in group['files']}


class TestTreeEntries:
    def test_a_fresh_directory_lists_nothing_rather_than_failing(self, client, monkeypatch):
        import app as app_module

        monkeypatch.setattr(app_module.Config, 'EXPORT_DIR', '')
        body = client.get('/api/exports/tree').get_json()
        assert body['ok'] is True and body['groups'] == [] and body['files'] == 0

    def test_files_sizes_kinds_and_download_rules_come_back(self, client, export_dir):
        body = client.get('/api/exports/tree').get_json()
        assert body['ok'] is True
        group = next(row for row in body['groups'] if row['id'] == '_历史产物')
        rows = {row['name']: row for row in group['files']}
        assert set(rows) == {'run-a.csv', 'script.py'}
        assert body['files'] == 2 and body['bytes'] > 0
        assert rows['run-a.csv']['kind'] == 'csv'
        assert rows['run-a.csv']['downloadable'] is True
        assert rows['script.py']['downloadable'] is False, 'a .py in the folder is shown but not served'

    def test_the_limit_bounds_each_group_not_the_totals(self, client, export_dir):
        body = client.get('/api/exports/tree?limit=1').get_json()
        group = next(row for row in body['groups'] if row['id'] == '_历史产物')
        assert len(group['files']) == 1
        # A nonsense limit falls back to the page default, never a 500.
        assert client.get('/api/exports/tree?limit=abc').get_json()['ok'] is True
        assert client.get('/api/exports/tree?limit=0').get_json()['ok'] is True


class TestDownload:
    def test_a_real_export_is_sent_as_an_attachment(self, client, export_dir):
        """The response is closed because the route served it from an open file: left to
        the garbage collector it surfaces as a ResourceWarning, and a warning here is a
        test that noticed something and passed anyway."""
        with client.get('/api/exports/download', query_string={'name': 'run-a.csv'}) as response:
            assert response.status_code == 200
            assert 'attachment' in response.headers.get('Content-Disposition', '')
            assert '三亚' in response.get_data(as_text=True)

    @pytest.mark.parametrize(
        'name',
        ['', 'missing.csv', '../outside.csv', '..\\outside.csv', 'sub/deep.csv', '/etc/passwd', None],
    )
    def test_anything_else_is_a_404_never_a_500(self, client, export_dir, name):
        """404 for both "not there" and "not allowed", so the route cannot be
        used to ask whether some path outside the directory exists."""
        response = client.get('/api/exports/download', query_string={'name': name})
        assert response.status_code == 404
        assert response.get_json()['ok'] is False

    def test_a_script_in_the_folder_is_not_served(self, client, export_dir):
        assert client.get('/api/exports/download', query_string={'name': 'script.py'}).status_code == 404

    def test_the_file_survives_a_download(self, client, export_dir):
        with client.get('/api/exports/download', query_string={'name': 'run-a.csv'}):
            pass
        assert os.path.exists(os.path.join(export_dir, 'run-a.csv'))


class TestDownloadBatch:
    def test_a_multi_selection_is_one_zip_with_exactly_those_files(self, client, export_dir):
        import io
        import zipfile

        with open(os.path.join(export_dir, 'run-b.csv'), 'w', encoding='utf-8') as handle:
            handle.write('标题,正文\n第二条,内容\n')
        response = client.post(
            '/api/exports/download-batch',
            json={'items': [{'name': 'run-a.csv'}, {'name': 'run-b.csv'}]},
        )
        assert response.status_code == 200
        assert 'zip' in response.headers.get('Content-Type', '')
        with zipfile.ZipFile(io.BytesIO(response.data)) as archive:
            assert sorted(archive.namelist()) == ['_历史产物/run-a.csv', '_历史产物/run-b.csv']
            assert '三亚' in archive.read('_历史产物/run-a.csv').decode('utf-8')

    def test_a_grouped_member_uses_a_forward_slash_on_every_platform(self, client, export_dir):
        import io
        import zipfile

        group_dir = os.path.join(export_dir, 'run-1')
        os.makedirs(group_dir)
        with open(os.path.join(group_dir, 'run-a.csv'), 'w', encoding='utf-8') as handle:
            handle.write('grouped')
        with zipfile.ZipFile(
            io.BytesIO(
                client.post(
                    '/api/exports/download-batch',
                    json={'items': [{'name': 'run-a.csv', 'group': 'run-1'}]},
                ).data
            )
        ) as archive:
            assert archive.namelist() == ['run-1/run-a.csv']

    def test_a_named_group_is_never_widened_to_the_root(self, client, export_dir):
        # ``run-a.csv`` exists at the legacy root; a request that names another group must not
        # silently download that file instead (and must not put the raw group in the ZIP path).
        response = client.post(
            '/api/exports/download-batch',
            json={'items': [{'name': 'run-a.csv', 'group': '../outside'}]},
        )
        assert response.status_code == 404

    def test_an_unsafe_member_refuses_the_whole_batch_by_name(self, client, export_dir):
        response = client.post(
            '/api/exports/download-batch',
            json={'items': [{'name': 'run-a.csv'}, {'name': 'script.py'}]},
        )
        assert response.status_code == 404
        assert 'script.py' in response.get_json()['error']

    def test_an_empty_or_malformed_selection_is_a_400(self, client, export_dir):
        assert client.post('/api/exports/download-batch', json={'items': []}).status_code == 400
        assert client.post('/api/exports/download-batch', json={}).status_code == 400
        assert client.post('/api/exports/download-batch', json={'items': [7]}).status_code == 400


class TestDelete:
    def test_one_file_goes_and_the_listing_shrinks(self, client, export_dir):
        response = client.post('/api/exports/delete', json={'name': 'run-a.csv'})
        assert response.get_json() == {
            'ok': True,
            'deleted': True,
            'name': 'run-a.csv',
            'group': '_历史产物',
        }
        assert not os.path.exists(os.path.join(export_dir, 'run-a.csv'))
        body = client.get('/api/exports/tree').get_json()
        names = {row['name'] for group in body['groups'] for row in group['files']}
        assert names == {'script.py'}

    def test_a_missing_name_is_a_400(self, client, export_dir):
        assert client.post('/api/exports/delete', json={}).status_code == 400
        assert client.post('/api/exports/delete', json={'name': '  '}).status_code == 400
        assert client.post('/api/exports/delete', json={'name': 7}).status_code == 400

    @pytest.mark.parametrize('name', ['../outside.csv', 'sub/deep.csv', '/etc/passwd'])
    def test_an_escaping_name_deletes_nothing(self, client, export_dir, tmp_path, name):
        body = client.post('/api/exports/delete', json={'name': name}).get_json()
        assert body['ok'] is False and body['deleted'] is False
        assert (tmp_path / 'outside.csv').exists()

    def test_a_second_delete_reports_false_without_failing(self, client, export_dir):
        assert client.post('/api/exports/delete', json={'name': 'run-a.csv'}).get_json()['ok'] is True
        assert client.post('/api/exports/delete', json={'name': 'run-a.csv'}).get_json()['ok'] is False

    def test_a_malformed_body_is_a_400_not_a_500(self, client, export_dir):
        assert client.post('/api/exports/delete', data='not json', content_type='application/json').status_code == 400


class TestTheTree:
    def test_one_run_is_one_folder(self, client, export_dir, monkeypatch):
        from runtime import stores

        store = stores.get_run_store()
        group_dir = os.path.join(export_dir, 'wf_2026-11-25_10-00-00')
        os.makedirs(group_dir)
        with open(os.path.join(group_dir, 'a.csv'), 'w', encoding='utf-8') as handle:
            handle.write('a\n')
        store.start_run('run-tree', 'wf', 'fp', export_dir=export_dir)
        store._execute(
            'UPDATE runs SET export_group=? WHERE run_id=?',
            ('wf_2026-11-25_10-00-00', 'run-tree'),
        )
        store.record_file('run-tree', 'n1', 'a.csv', 'export', group='wf_2026-11-25_10-00-00')
        body = client.get('/api/exports/tree').get_json()
        group = next(row for row in body['groups'] if row['id'] == 'wf_2026-11-25_10-00-00')
        assert group['files'][0]['name'] == 'a.csv'
        # The tree serves the same entry shape as the flat list; without ``kind`` the report
        # viewer disappears, and without ``downloadable`` the panel offers a 404 download.
        assert group['files'][0]['kind'] == 'csv'
        assert group['files'][0]['downloadable'] is True
        assert group['run_id'] == 'run-tree'

    def test_a_group_member_cannot_escape(self, client, export_dir):
        body = client.get('/api/exports/download', query_string={'group': '../x', 'name': 'a.csv'})
        assert body.status_code == 404


class TestClearAll:
    """``/api/exports/clear`` — the panel's 清空, which must reuse the per-file rules."""

    def test_every_listed_file_goes_and_nothing_outside_the_folder_follows(self, client, export_dir, tmp_path):
        """The bulk route deletes by calling the same resolver the single button calls, over
        exactly the listing the panel shows. That is what keeps the two from drifting: a name
        in a sub-directory is not in the listing, and a sibling of the folder is not either.
        """
        nested = tmp_path / 'exports' / 'sub'
        nested.mkdir()
        (nested / 'deep.csv').write_text('a\n', encoding='utf-8')

        body = client.post('/api/exports/clear', json={'confirm': True}).get_json()

        assert body['ok'] is True
        assert body['removed'] == 2 and body['left'] == 1
        assert not os.path.exists(os.path.join(export_dir, 'run-a.csv'))
        assert not os.path.exists(os.path.join(export_dir, 'script.py'))
        assert (nested / 'deep.csv').exists(), '清空 is not a recursive delete'
        assert (tmp_path / 'outside.csv').exists()

    @pytest.mark.parametrize('payload', [{}, {'confirm': False}, {'confirm': 'yes'}])
    def test_it_refuses_without_an_explicit_confirm(self, client, export_dir, payload):
        assert client.post('/api/exports/clear', json=payload).status_code == 400
        assert os.path.exists(os.path.join(export_dir, 'run-a.csv'))

    def test_a_run_that_is_writing_part_files_here_is_refused_outright(self, client, app_module, export_dir):
        """A streaming node appends into this very directory, and the panel cannot tell a
        finished artefact from one still being written — so unlike the run records (which
        spare the live row and clear the rest), this one declines the whole request."""
        app_module.execution_state.update({'running': True, 'run_id': 'r-live'})
        try:
            response = client.post('/api/exports/clear', json={'confirm': True})
        finally:
            app_module.execution_state.update({'running': False, 'run_id': ''})
        assert response.status_code == 409
        assert t('exports.clearBusy') in response.get_json()['error']
        assert os.path.exists(os.path.join(export_dir, 'run-a.csv'))

    def test_an_empty_folder_is_a_clean_answer_rather_than_an_error(self, client, export_dir):
        assert client.post('/api/exports/clear', json={'confirm': True}).get_json() == {
            'ok': True,
            'removed': 2,
            'left': 0,
        }
        assert client.post('/api/exports/clear', json={'confirm': True}).get_json() == {
            'ok': True,
            'removed': 0,
            'left': 0,
        }

    def test_a_folder_larger_than_the_listing_cap_is_still_emptied(self, client, export_dir):
        """The panel's list is capped (``MAX_ENTRIES``) while 清空 promises the whole folder.

        One pass over a truncated listing would delete the newest few hundred and reload a
        panel that still holds files — reporting a clear that did not happen. So the clear
        repeats until a pass removes nothing, and this proves it against the real cap.
        """
        from services.exports.browser import MAX_ENTRIES

        for index in range(MAX_ENTRIES + 3):
            with open(os.path.join(export_dir, f'bulk-{index}.csv'), 'w', encoding='utf-8') as handle:
                handle.write('a\n')
        before = len(os.listdir(export_dir))
        assert before > MAX_ENTRIES, 'the fixture must actually overflow the listing'

        body = client.post('/api/exports/clear', json={'confirm': True}).get_json()

        assert body['ok'] is True
        assert body['removed'] == before and body['left'] == 0
        assert os.listdir(export_dir) == []

    def test_a_pinned_page_does_not_stop_the_sweep_behind_it(self, client, export_dir, monkeypatch):
        """All of the first listing page being 固定 used to end the sweep with files left behind."""
        from services import lock_store
        from services.exports import browser

        real = browser.list_exports
        monkeypatch.setattr(browser, 'list_exports', lambda where, offset=0: real(where, limit=2, offset=offset))
        for name, stamp in (('pinned-1.csv', 300), ('pinned-2.csv', 200), ('free.csv', 100)):
            path = os.path.join(export_dir, name)
            with open(path, 'w', encoding='utf-8') as handle:
                handle.write('a\n')
            os.utime(path, (stamp, stamp))
        lock_store.set_locked('exports', '_历史产物/pinned-1.csv', True)
        lock_store.set_locked('exports', '_历史产物/pinned-2.csv', True)
        try:
            body = client.post('/api/exports/clear', json={'confirm': True}).get_json()

            assert body['ok'] is True and body['left'] == 2, body
            assert not os.path.exists(os.path.join(export_dir, 'free.csv'))
            assert os.path.exists(os.path.join(export_dir, 'pinned-1.csv'))
        finally:
            # The lock ledger is process-wide and outlives the request: leaving these pinned
            # changes the answer every later locks/clear test reads.
            lock_store.set_locked('exports', '_历史产物/pinned-1.csv', False)
            lock_store.set_locked('exports', '_历史产物/pinned-2.csv', False)


class TestSmartClear:
    """``/api/exports/ledger`` + ``/clear-run`` + ``/clear-run-parts`` — the 智能清除 pair.

    These act on the run→files ledger, not a directory scan: a run's files are what the ledger
    says they are. The tests seed a run's files through the real store (the same singleton the
    route reads), create them on disk in the temp export dir, then assert what a clear removes,
    what it keeps (a “固定” file; the merged file under a shards-only clear; the OTHER node's
    shards), and that the ledger tracks reality afterwards.
    """

    def _seed(self, app_module, export_dir, run_id, entries):
        """Create each ``(node_id, name, kind)`` file on disk and record it against *run_id*."""
        store = app_module.get_run_store()
        store.start_run(run_id, '热门榜', 'fp-smart')
        for node_id, name, kind in entries:
            with open(os.path.join(export_dir, name), 'w', encoding='utf-8') as handle:
                handle.write('x\n')
            store.record_file(run_id, node_id, name, kind)
        return store

    def test_the_ledger_lists_only_runs_that_wrote_files(self, client, app_module, export_dir):
        self._seed(app_module, export_dir, 'r1', [('node-2', 'a.part001.csv', 'part'), ('', 'a.csv', 'merged')])
        ledger = client.get('/api/exports/ledger').get_json()['ledger']
        assert [e['run_id'] for e in ledger] == ['r1']
        assert ledger[0]['workflow_name'] == '热门榜'
        assert {f['name'] for f in ledger[0]['files']} == {'a.part001.csv', 'a.csv'}
        assert ledger[0]['node_ids'] == ['node-2']
        # A run that wrote nothing is not offered — the selector is only ever actionable entries.
        app_module.get_run_store().start_run('r-empty', '空', 'fp-e')
        assert 'r-empty' not in [e['run_id'] for e in client.get('/api/exports/ledger').get_json()['ledger']]

    def test_clear_run_removes_every_file_the_record_wrote(self, client, app_module, export_dir):
        store = self._seed(
            app_module,
            export_dir,
            'r1',
            [
                ('node-2', 'a.part001.csv', 'part'),
                ('node-2', 'a.csv', 'merged'),
                ('node-2', 'a.live.csv', 'live'),
                ('', 'report-x.html', 'report'),
            ],
        )
        body = client.post('/api/exports/clear-run', json={'run_id': 'r1', 'confirm': True}).get_json()
        assert body['ok'] is True and body['removed'] == 4 and body['requested'] == 4
        for name in ('a.part001.csv', 'a.csv', 'a.live.csv', 'report-x.html'):
            assert not os.path.exists(os.path.join(export_dir, name))
        assert os.path.exists(os.path.join(export_dir, 'run-a.csv')), (
            '按运行清除 is not 清空: files no run wrote stay put'
        )
        assert store.files_for_run('r1') == [], 'the map follows the files it described'

    def test_clear_run_skips_a_pinned_file_and_keeps_its_ledger_row(self, client, app_module, export_dir):
        from services import lock_store

        store = self._seed(app_module, export_dir, 'r1', [('node-2', 'a.csv', 'merged'), ('node-2', 'b.csv', 'export')])
        lock_store.set_locked('exports', '_历史产物/a.csv', True)
        try:
            body = client.post('/api/exports/clear-run', json={'run_id': 'r1', 'confirm': True}).get_json()
        finally:
            lock_store.set_locked('exports', '_历史产物/a.csv', False)
        assert body['removed'] == 1 and body['skipped_locked'] == 1
        assert os.path.exists(os.path.join(export_dir, 'a.csv')), '“固定” outlives a clear'
        assert not os.path.exists(os.path.join(export_dir, 'b.csv'))
        # The skipped file is still in the ledger (it exists); the removed one is forgotten.
        assert {f['name'] for f in store.files_for_run('r1')} == {'a.csv'}

    def test_clear_run_refuses_without_confirm_and_while_a_run_is_writing(self, client, app_module, export_dir):
        self._seed(app_module, export_dir, 'r1', [('node-2', 'a.csv', 'merged')])
        assert client.post('/api/exports/clear-run', json={'run_id': 'r1'}).status_code == 400
        assert os.path.exists(os.path.join(export_dir, 'a.csv'))
        assert client.post('/api/exports/clear-run', json={'run_id': '', 'confirm': True}).status_code == 400
        app_module.execution_state.update({'running': True, 'run_id': 'r-live'})
        try:
            response = client.post('/api/exports/clear-run', json={'run_id': 'r1', 'confirm': True})
        finally:
            app_module.execution_state.update({'running': False, 'run_id': ''})
        assert response.status_code == 409
        assert t('exports.clearBusy') in response.get_json()['error']
        assert os.path.exists(os.path.join(export_dir, 'a.csv'))

    def test_clear_run_leaves_the_run_record_and_rows_untouched(self, client, app_module, export_dir):
        # This clears DISK artefacts, not history: the record and its checkpointed rows survive.
        store = self._seed(app_module, export_dir, 'r1', [('node-2', 'a.csv', 'merged')])
        store.begin_node('r1', 'node-2', 'source', '标题', 'fp')
        store.append_rows('r1', 'node-2', [{'正文': '三亚'}])
        client.post('/api/exports/clear-run', json={'run_id': 'r1', 'confirm': True})
        assert store.get_run('r1') is not None
        assert len(store.load_rows('r1', 'node-2')) == 1

    def test_clear_run_parts_targets_only_that_nodes_shards(self, client, app_module, export_dir):
        store = self._seed(
            app_module,
            export_dir,
            'r1',
            [
                ('node-2', 'a.part001.csv', 'part'),
                ('node-2', 'a.part002.csv', 'part'),
                ('node-2', 'a.csv', 'merged'),
                ('node-3', 'b.part001.csv', 'part'),
                ('node-3', 'b.csv', 'merged'),
            ],
        )
        body = client.post(
            '/api/exports/clear-run-parts', json={'run_id': 'r1', 'node_id': 'node-2', 'confirm': True}
        ).get_json()
        assert body['ok'] is True and body['removed'] == 2 and body['requested'] == 2
        for name in ('a.part001.csv', 'a.part002.csv'):
            assert not os.path.exists(os.path.join(export_dir, name)), 'the target node’s shards go'
        for name in ('a.csv', 'b.part001.csv', 'b.csv'):
            assert os.path.exists(os.path.join(export_dir, name)), 'merged + the OTHER node survive untouched'
        # node-2 keeps its merged row but loses the part rows; node-3 is entirely intact.
        assert {f['name'] for f in store.files_for_run('r1', node_id='node-2')} == {'a.csv'}
        assert {f['name'] for f in store.files_for_run('r1', node_id='node-3')} == {'b.part001.csv', 'b.csv'}

    def test_clear_run_parts_refuses_without_confirm(self, client, app_module, export_dir):
        self._seed(app_module, export_dir, 'r1', [('node-2', 'a.part001.csv', 'part')])
        assert (
            client.post('/api/exports/clear-run-parts', json={'run_id': 'r1', 'node_id': 'node-2'}).status_code == 400
        )
        assert client.post('/api/exports/clear-run-parts', json={'run_id': 'r1', 'confirm': True}).status_code == 400, (
            'a node_id is required'
        )
        assert os.path.exists(os.path.join(export_dir, 'a.part001.csv'))

    def test_clearing_a_single_file_forgets_it_from_every_ledger(self, client, app_module, export_dir):
        # The per-row 删除 and 清空 must not leave a ledger promising a file that is gone.
        self._seed(app_module, export_dir, 'r1', [('node-2', 'a.csv', 'merged')])
        client.post('/api/exports/delete', json={'name': 'a.csv'})
        assert 'r1' not in [e['run_id'] for e in client.get('/api/exports/ledger').get_json()['ledger']]


class TestClearName:
    """``/api/exports/clear-name`` removes one shard BATCH by name (the panel's per-shard button).
    The whole value is in what it refuses to touch: the merged file, other stems, other extensions
    and “固定”pinned shards survive, and a non-shard name / a missing confirm / a live run are each refused."""

    def _seed_shards(self, export_dir):
        for name in ['a.part000.csv', 'a.part001.csv', 'a.csv', 'b.part000.csv', 'a.part000.json']:
            with open(os.path.join(export_dir, name), 'w', encoding='utf-8') as handle:
                handle.write('x\n')

    def test_clears_the_whole_batch_and_keeps_merged_and_other_kinds(self, client, export_dir):
        self._seed_shards(export_dir)
        body = client.post('/api/exports/clear-name', json={'name': 'a.part000.csv', 'confirm': True}).get_json()
        assert body['ok'] is True and body['removed'] == 2 and body['requested'] == 2, body
        assert not os.path.exists(os.path.join(export_dir, 'a.part000.csv'))
        assert not os.path.exists(os.path.join(export_dir, 'a.part001.csv'))
        assert os.path.exists(os.path.join(export_dir, 'a.csv')), 'the merged file must survive a shard-batch clear'
        assert os.path.exists(os.path.join(export_dir, 'b.part000.csv')), 'a different stem must survive'
        assert os.path.exists(os.path.join(export_dir, 'a.part000.json')), 'a different extension must survive'

    def test_a_non_shard_name_is_refused_by_name(self, client, export_dir):
        self._seed_shards(export_dir)
        response = client.post('/api/exports/clear-name', json={'name': 'a.csv', 'confirm': True})
        assert response.status_code == 400, 'a merged file is not a batch; the route must name the refusal'
        assert os.path.exists(os.path.join(export_dir, 'a.part000.csv')), 'a refusal deletes nothing'

    def test_it_refuses_without_an_explicit_confirm(self, client, export_dir):
        self._seed_shards(export_dir)
        assert client.post('/api/exports/clear-name', json={'name': 'a.part000.csv'}).status_code == 400
        assert os.path.exists(os.path.join(export_dir, 'a.part001.csv'))

    def test_a_live_run_is_refused_outright(self, client, app_module, export_dir):
        self._seed_shards(export_dir)
        app_module.execution_state.update({'running': True, 'run_id': 'r-live'})
        try:
            response = client.post('/api/exports/clear-name', json={'name': 'a.part000.csv', 'confirm': True})
            assert response.status_code == 409, 'a streaming node is writing these very shards'
        finally:
            app_module.execution_state.update({'running': False, 'run_id': ''})
        assert os.path.exists(os.path.join(export_dir, 'a.part001.csv')), 'a refused clear touches nothing'

    def test_the_post_stop_window_still_refuses_a_bulk_clear(self, client, app_module, export_dir):
        """停止 clears ``running`` at its TOP, but the worker keeps merging part files for tens
        of seconds. Asking only the flag let “清空” delete the shards mid-merge; the bulk clear
        must ask the SAME live-run line the run-record routes do — a live thread is busy."""

        class _AliveThread:
            def is_alive(self):
                return True

        self._seed_shards(export_dir)
        app_module.execution_state.update({'running': False, 'run_id': 'r-live', 'open_records': ['r-live']})
        app_module.execution_state['thread'] = _AliveThread()
        try:
            response = client.post('/api/exports/clear', json={'confirm': True})
            assert response.status_code == 409, 'the worker is still writing this very folder'
        finally:
            app_module.execution_state.update({'running': False, 'run_id': '', 'open_records': [], 'thread': None})
        assert os.path.exists(os.path.join(export_dir, 'a.part001.csv')), 'a refused clear touches nothing'

    def test_a_pinned_shard_is_kept_and_reported(self, client, export_dir):
        self._seed_shards(export_dir)
        client.post('/api/locks', json={'panel': 'exports', 'key': '_历史产物/a.part001.csv', 'locked': True})
        try:
            body = client.post('/api/exports/clear-name', json={'name': 'a.part000.csv', 'confirm': True}).get_json()
            assert body['removed'] == 1 and body['skipped_locked'] == 1, body
            assert os.path.exists(os.path.join(export_dir, 'a.part001.csv')), 'a 固定 shard outlives the batch clear'
        finally:
            # Release the pin: the lock store is process-wide, and a left-behind “固定” entry
            # would make a later test that asserts the exact lock set see a key it never added.
            client.post('/api/locks', json={'panel': 'exports', 'key': '_历史产物/a.part001.csv', 'locked': False})


class TestAStagedFileIsNotAnExport:
    """``save`` writes ``<stem>.<hex>.part<ext>`` and renames it in one step.

    The staged name kept the REAL extension, so the listing offered a half-written ``.csv`` (sorted,
    downloadable, indistinguishable from a finished export) and a kill mid-write left it there for
    good. It is a write in progress, not an export: invisible, unnameable, undownloadable — while the
    SHARD naming (``a.part000.csv``, a real export split by ``batch_size``) keeps working, because
    that is ``.part<digits>.`` and not the writer's ``.part.`` marker.
    """

    @staticmethod
    def _stage(export_dir: str, name: str = 'run-b.ab12cd34.part.csv') -> str:
        path = os.path.join(export_dir, name)
        with open(path, 'w', encoding='utf-8') as handle:
            handle.write('half a table')
        return path

    def test_the_listing_does_not_offer_a_half_written_file(self, client, export_dir):
        self._stage(export_dir)
        assert _tree_names(client) == {'run-a.csv', 'script.py'}

    def test_a_download_cannot_name_it(self, client, export_dir):
        self._stage(export_dir)
        response = client.get('/api/exports/download', query_string={'name': 'run-b.ab12cd34.part.csv'})
        assert response.status_code == 404

    def test_the_shard_naming_is_still_a_real_export(self, client, export_dir):
        """``Sanyo.part000.csv`` is a finished batch, not a temp file."""
        path = os.path.join(export_dir, 'big.part000.csv')
        with open(path, 'w', encoding='utf-8') as handle:
            handle.write('标题\n三亚\n')
        assert 'big.part000.csv' in _tree_names(client)
