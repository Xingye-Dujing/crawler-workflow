"""The git service: real repositories, argv-only writes, named refusals."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from services import git

pytestmark = [
    pytest.mark.unit,
    pytest.mark.skipif(shutil.which('git') is None, reason='git not installed'),
]


def _identity(root: str) -> None:
    git.run(['config', 'user.email', 'tests@example.invalid'], root)
    git.run(['config', 'user.name', 'Tests'], root)
    git.run(['config', 'commit.gpgsign', 'false'], root)


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / 'work'
    root.mkdir()
    git.perform('init', str(root))
    _identity(str(root))
    (root / 'a.txt').write_text('one\n', encoding='utf-8')
    (root / 'b.txt').write_text('two\n', encoding='utf-8')
    return str(root)


def test_a_repository_is_discovered_and_its_state_is_read(repo):
    state = git.repo_of(repo)
    assert Path(state['root']).resolve() == Path(repo).resolve()
    assert {row['path'] for row in state['changes']} == {'a.txt', 'b.txt'}
    assert all(row['untracked'] for row in state['changes'])
    assert state['branch']['name']


def test_a_non_repository_is_refused_by_name(tmp_path):
    plain = tmp_path / 'plain'
    plain.mkdir()
    with pytest.raises(git.GitError) as refused:
        git.root_for(str(plain))
    assert refused.value.key == 'git.notRepo'


def test_without_a_path_or_a_project_there_is_no_default(tmp_path, monkeypatch):
    from services.projects import store

    monkeypatch.setattr(store, 'active_project', lambda: None)
    with pytest.raises(git.GitError) as refused:
        git.root_for('')
    assert refused.value.key == 'git.noRepo'


def test_stage_then_commit_is_real(repo):
    git.perform('stage', repo, {'paths': ['a.txt']})
    staged = git.status(repo)
    row = next(item for item in staged['changes'] if item['path'] == 'a.txt')
    assert row['staged'] is True
    answer = git.perform('commit', repo, {'message': '功能更新：add a'})
    assert answer['ok'] is True and answer['commit']
    assert [row['subject'] for row in git.log(repo)] == ['功能更新：add a']


def test_the_plan_is_the_command_that_runs(repo):
    planned = git.plan('stage', repo, {'paths': ['a.txt']})['command']
    ran = git.perform('stage', repo, {'paths': ['a.txt']})['command']
    assert planned[1:] == ran[1:], 'the preview must be the executed argv'
    assert planned[:2] == ['git', 'add']


def test_a_path_that_climbs_out_is_refused(tmp_path, repo):
    outside = tmp_path / 'outside.txt'
    outside.write_text('x', encoding='utf-8')
    for bad in ('../outside.txt', str(outside), 'a/../../outside.txt'):
        with pytest.raises(git.GitError) as refused:
            git.perform('stage', repo, {'paths': [bad]})
        assert refused.value.key == 'git.badPath'
    with pytest.raises(git.GitError) as empty:
        git.perform('stage', repo, {'paths': []})
    assert empty.value.key == 'git.noPaths'


def test_a_branch_name_git_rejects_is_refused(repo):
    with pytest.raises(git.GitError) as refused:
        git.perform('branch_create', repo, {'branch': 'bad name'})
    assert refused.value.key == 'git.badBranch'
    git.perform('stage', repo, {'paths': ['a.txt']})
    git.perform('commit', repo, {'message': 'first'})
    created = git.perform('branch_create', repo, {'branch': 'feature/x'})
    assert created['ok'] is True
    assert 'feature/x' in git.branches(repo)['branches']


def test_an_empty_commit_message_is_refused(repo):
    with pytest.raises(git.GitError) as refused:
        git.perform('commit', repo, {'message': '  '})
    assert refused.value.key == 'git.emptyMessage'


def test_discard_restores_only_the_named_file(repo):
    git.perform('stage', repo, {'paths': ['a.txt', 'b.txt']})
    git.perform('commit', repo, {'message': 'both'})
    (Path(repo) / 'a.txt').write_text('changed\n', encoding='utf-8')
    (Path(repo) / 'b.txt').write_text('also changed\n', encoding='utf-8')
    git.perform('discard', repo, {'paths': ['a.txt']})
    assert (Path(repo) / 'a.txt').read_text(encoding='utf-8') == 'one\n'
    assert (Path(repo) / 'b.txt').read_text(encoding='utf-8') == 'also changed\n'


def test_a_non_fast_forward_pull_is_refused_not_merged(tmp_path, repo):
    bare = tmp_path / 'origin.git'
    git.run(['init', '--bare', str(bare)], repo)
    git.run(['remote', 'add', 'origin', str(bare)], repo)
    git.perform('stage', repo, {'paths': ['a.txt', 'b.txt']})
    git.perform('commit', repo, {'message': 'first'})
    git.run(['push', '-u', 'origin', 'HEAD'], repo)
    other = tmp_path / 'other'
    git.run(['clone', str(bare), str(other)], repo)
    _identity(str(other))
    (other / 'from-other.txt').write_text('x', encoding='utf-8')
    git.perform('stage', str(other), {'paths': ['from-other.txt']})
    git.perform('commit', str(other), {'message': 'other'})
    git.run(['push'], str(other))
    (Path(repo) / 'local.txt').write_text('y', encoding='utf-8')
    git.perform('stage', repo, {'paths': ['local.txt']})
    git.perform('commit', repo, {'message': 'local'})
    with pytest.raises(git.GitError) as refused:
        git.perform('pull', repo)
    assert refused.value.key == 'git.pullFailed'


def test_a_credential_in_gits_own_text_is_redacted():
    text = git._redact('fatal: https://user:sekret@github.com/x/y.git denied')
    assert 'sekret' not in text
    assert 'https://***@github.com' in text
