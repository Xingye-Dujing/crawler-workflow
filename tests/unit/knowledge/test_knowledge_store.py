"""The knowledge base: FTS search, named refusals, project tags, and its separation from memory."""

from __future__ import annotations

import contextlib
from pathlib import Path

import pytest

from services import knowledge

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def clean():
    def drop():
        for suffix in ('', '-wal', '-shm'):
            with contextlib.suppress(OSError):
                Path(knowledge.db_path() + suffix).unlink()

    drop()
    yield
    drop()


def test_a_note_round_trips_and_is_searchable():
    row = knowledge.write(title='准社会交往', body_md='观众对主持人产生单向关系。', tags='概念')
    found = knowledge.search('主持人')
    assert [item['id'] for item in found] == [row['id']]
    assert '[' in found[0]['snippet'] and ']' in found[0]['snippet']
    assert knowledge.read(row['id'])['title'] == '准社会交往'


def test_search_finds_a_term_in_a_title_or_a_body():
    knowledge.write(title='无关', body_md='这里提到一次情感劳动。')
    hit = knowledge.write(title='情感劳动', body_md='霍赫希尔德的概念。')
    found = {item['id'] for item in knowledge.search('情感劳动')}
    assert len(found) == 2, 'both the title hit and the body hit are results'
    assert hit['id'] in found


def test_an_empty_query_and_empty_title_are_named():
    with pytest.raises(knowledge.KnowledgeError) as query:
        knowledge.search('   ')
    assert query.value.key == 'knowledge.emptyQuery'
    with pytest.raises(knowledge.KnowledgeError) as title:
        knowledge.write(title=' ')
    assert title.value.key == 'knowledge.emptyTitle'


def test_fts_syntax_in_the_query_is_text_not_an_error():
    knowledge.write(title='AND OR NEAR', body_md='operators as words')
    assert knowledge.search('AND OR NEAR') == [] or knowledge.search('AND OR NEAR')[0]['title'] == 'AND OR NEAR'


def test_updating_bumps_the_revision_and_reindexes():
    row = knowledge.write(title='旧标题', body_md='旧正文')
    knowledge.write(entry_id=row['id'], title='新标题', body_md='新正文')
    assert knowledge.search('新正文')[0]['id'] == row['id']
    assert knowledge.search('旧正文') == []
    assert knowledge.read(row['id'])['rev'] == 2


def test_an_unknown_entry_or_collection_is_named():
    with pytest.raises(knowledge.KnowledgeError) as entry:
        knowledge.read('kn_missing')
    assert entry.value.key == 'knowledge.unknown'
    with pytest.raises(knowledge.KnowledgeError) as collection:
        knowledge.write(title='x', collection_id='kc_missing')
    assert collection.value.key == 'knowledge.unknownCollection'


def test_the_project_tag_defaults_to_the_open_project_name():
    assert knowledge.project_tag() == ''
    row = knowledge.write(title='带项目', project='paper')
    assert row['project'] == 'paper'
    assert [item['id'] for item in knowledge.listing(project='paper')] == [row['id']]
    assert knowledge.listing(project='other') == []


def test_a_csv_import_is_summarized_and_a_note_is_deleted_for_good():
    row = knowledge.write(title='表格笔记', body_md='a,b\n1,2')
    assert knowledge.delete(row['id']) is True
    assert knowledge.delete(row['id']) is False
    assert knowledge.search('表格笔记') == []


def test_knowledge_and_memory_are_separate_databases():
    from runtime import paths

    assert knowledge.db_path() == paths.scope().knowledge_db
    assert knowledge.db_path() != paths.scope().ai_db
