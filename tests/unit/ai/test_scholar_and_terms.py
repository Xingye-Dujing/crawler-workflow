"""Literature and term lookup: the canonical table, the dedupe rule, and the refusals that name a source.

Every network answer is a fixture here. What these cases prove is the part that would otherwise be
discovered at a user's desk: which columns a source fills, what the runner does with a duplicate DOI, a
year floor, one broken index, an unknown source, and a 知网 request with no saved login.
"""

from __future__ import annotations

import threading
import time

import pytest

from services.browser import http, scholar, terms
from services.browser.errors import BrowserError
from services.browser.scholar import arxiv, cnki, crossref, openalex, pubmed

pytestmark = pytest.mark.unit

OPENALEX = {
    'results': [
        {
            'id': 'https://openalex.org/W1',
            'doi': 'https://doi.org/10.1/a',
            'title': 'A study',
            'publication_year': 2021,
            'authorships': [{'display_name': 'Ann Lee', 'institutions': [{'display_name': 'Some University'}]}],
            'primary_location': {'source': {'display_name': 'Journal of Tests'}},
            'biblio': {'volume': '3', 'issue': '2', 'first_page': '11', 'last_page': '19'},
            'keywords': [{'display_name': 'testing'}],
            'abstract_inverted_index': {'Hello': [0], 'world': [1]},
            'cited_by_count': 7,
        }
    ]
}

CROSSREF = {
    'message': {
        'items': [
            {
                'DOI': '10.1/a',
                'title': ['A study'],
                'author': [{'family': 'Lee', 'given': 'Ann'}],
                'container-title': ['Journal of Tests'],
                'issued': {'date-parts': [[2021, 3]]},
                'page': '11-19',
                'subject': ['Testing'],
                'abstract': '<jats:p>Hello world</jats:p>',
                'reference': [{'unstructured': 'Ref one'}],
                'is-referenced-by-count': 9,
            }
        ]
    }
}

ARXIV_XML = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>http://arxiv.org/abs/2401.00001v1</id>
    <title>Preprint title</title>
    <summary>Preprint abstract</summary>
    <published>2024-01-02T00:00:00Z</published>
    <author><name>A One</name></author>
    <arxiv:doi>10.1/arxiv</arxiv:doi>
    <category term="cs.CL"/>
  </entry>
</feed>
"""

PUBMED_XML = """<?xml version="1.0"?>
<PubmedArticleSet>
  <PubmedArticle>
    <MedlineCitation>
      <PMID>123456</PMID>
      <Article>
        <ArticleTitle>Biomedical title</ArticleTitle>
        <Abstract><AbstractText Label="BACKGROUND">Some background</AbstractText></Abstract>
        <AuthorList><Author><LastName>Doe</LastName><ForeName>Jane</ForeName></Author></AuthorList>
        <Journal><Title>BMJ</Title><JournalIssue><Volume>3</Volume><Issue>2</Issue>
          <PubDate><Year>2021</Year></PubDate></JournalIssue></Journal>
        <Pagination><MedlinePgn>1-9</MedlinePgn></Pagination>
      </Article>
      <KeywordList><Keyword>keyword one</Keyword></KeywordList>
    </MedlineCitation>
    <PubmedData><ArticleIdList><ArticleId IdType="doi">10.2/y</ArticleId></ArticleIdList></PubmedData>
  </PubmedArticle>
</PubmedArticleSet>
"""


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    from crawlers.engine import pacing

    monkeypatch.setattr(pacing, 'nap', lambda seconds: None)


def _patch_json(monkeypatch, mapping: dict):
    def fake(source, url, params=None):
        for marker, value in mapping.items():
            if marker in url:
                if isinstance(value, Exception):
                    raise value
                return value
        raise AssertionError(f'unexpected URL {url}')

    monkeypatch.setattr(http, 'json_of', fake)


def _patch_text(monkeypatch, mapping: dict):
    def fake(source, url, params=None):
        for marker, value in mapping.items():
            if marker in url:
                return value
        raise AssertionError(f'unexpected URL {url}')

    monkeypatch.setattr(http, 'text_of', fake)


# ─── the mapping each source owns ────────────────────────────────────────


class TestSourceMapping:
    def test_openalex_fills_the_canonical_columns_including_citations(self, monkeypatch):
        _patch_json(monkeypatch, {'api.openalex.org': OPENALEX})
        rows = openalex.fetch('testing', 5, 0, time.monotonic() + 5, '')
        record = rows[0]
        assert record['题名'] == 'A study'
        assert record['DOI'] == '10.1/a'
        assert record['作者单位'] == 'Some University'
        assert record['摘要'] == 'Hello world'
        assert record['页码'] == '11-19'
        assert record['格式'] == 'OpenAlex'
        assert record['引用次数'] == '7'

    def test_crossref_strips_jats_markup_and_keeps_references(self, monkeypatch):
        _patch_json(monkeypatch, {'api.crossref.org': CROSSREF})
        rows = crossref.fetch('testing', 5, 0, time.monotonic() + 5, '')
        record = rows[0]
        assert record['摘要'] == 'Hello world'
        assert record['参考文献'] == 'Ref one'
        assert record['年份'] == '2021'
        assert record['格式'] == 'Crossref'

    def test_arxiv_reads_atom_by_tag(self, monkeypatch):
        _patch_text(monkeypatch, {'export.arxiv.org': ARXIV_XML})
        rows = arxiv.fetch('testing', 5, 0, time.monotonic() + 5, '')
        assert rows[0]['题名'] == 'Preprint title'
        assert rows[0]['DOI'] == '10.1/arxiv'
        assert rows[0]['年份'] == '2024'
        assert rows[0]['格式'] == 'arXiv'

    def test_pubmed_reads_two_calls_and_keeps_the_label(self, monkeypatch):
        _patch_json(monkeypatch, {'esearch.fcgi': {'esearchresult': {'idlist': ['123456']}}})
        _patch_text(monkeypatch, {'efetch.fcgi': PUBMED_XML})
        rows = pubmed.fetch('testing', 5, 0, time.monotonic() + 5, '')
        record = rows[0]
        assert record['记录ID'] == '123456'
        assert record['DOI'] == '10.2/y'
        assert record['摘要'] == 'BACKGROUND: Some background'
        assert record['作者'] == 'Doe, Jane'
        assert record['格式'] == 'PubMed'

    def test_cnki_without_a_saved_login_is_refused_before_any_browser_starts(self):
        with pytest.raises(BrowserError) as refused:
            cnki.fetch('anything', 5, 0, time.monotonic() + 5, '')
        assert refused.value.key == 'ai.browserScholarLogin'


# ─── the runner's rules ──────────────────────────────────────────────────


class TestTheRunner:
    def test_one_doi_from_two_indices_is_one_row(self, monkeypatch):
        _patch_json(monkeypatch, {'api.openalex.org': OPENALEX, 'api.crossref.org': CROSSREF})
        found = scholar.run('testing', sources=('openalex', 'crossref'), deadline=time.monotonic() + 5)
        assert found['count'] == 1
        assert found['results'][0]['格式'] == 'OpenAlex', 'the first source wins the duplicate'

    def test_the_year_floor_drops_known_earlier_years(self, monkeypatch):
        _patch_json(monkeypatch, {'api.openalex.org': OPENALEX})
        found = scholar.run('testing', sources=('openalex',), year_from=2022, deadline=time.monotonic() + 5)
        assert found['count'] == 0

    def test_a_broken_index_is_recorded_and_the_next_one_answers(self, monkeypatch):
        _patch_json(
            monkeypatch,
            {
                'api.openalex.org': BrowserError('ai.browserScholarSource', source='openalex', detail='HTTP 500'),
                'api.crossref.org': CROSSREF,
            },
        )
        found = scholar.run('testing', sources=('openalex', 'crossref'), deadline=time.monotonic() + 5)
        assert found['count'] == 1
        assert 'openalex' in found['tried'][0]

    def test_every_index_failing_raises_with_each_reason(self, monkeypatch):
        _patch_json(
            monkeypatch,
            {'api.openalex.org': BrowserError('ai.browserScholarSource', source='openalex', detail='HTTP 500')},
        )
        with pytest.raises(BrowserError) as refused:
            scholar.run('testing', sources=('openalex',), deadline=time.monotonic() + 5)
        assert refused.value.key == 'ai.browserScholarFailed'
        assert 'openalex' in refused.value.params['tried']

    def test_an_unknown_source_is_refused_by_name(self):
        with pytest.raises(BrowserError) as refused:
            scholar.run('x', sources=('scopus',), deadline=time.monotonic() + 5)
        assert refused.value.key == 'ai.browserScholarUnknown'


# ─── saving a corpus ─────────────────────────────────────────────────────


class TestCollect:
    def test_collect_registers_one_dataset_with_the_canonical_columns(self, monkeypatch):
        from ai.tools import browser as tools
        from runtime import stores

        _patch_json(monkeypatch, {'api.openalex.org': OPENALEX})
        saved = {}

        def fake_register(frame, name='dataset', source='upload'):
            saved.update({'columns': list(frame.columns), 'rows': len(frame), 'name': name, 'source': source})
            return 'ds_1', True

        monkeypatch.setattr(stores, 'register_dataset_result', fake_register)
        got = tools.tool_scholar_collect(
            {'query': 'testing', 'sources': ['openalex'], 'name': 'corpus'},
            {'account': ''},
        )
        assert got['dataset_id'] == 'ds_1' and got['rows'] == 1
        assert saved['source'] == 'browser'
        assert saved['columns'][:3] == ['记录ID', '题名', '作者']
        assert '引用次数' in saved['columns']

    def test_an_empty_search_does_not_write_an_empty_dataset(self, monkeypatch):
        from ai.errors import AIError
        from ai.tools import browser as tools

        _patch_json(monkeypatch, {'api.openalex.org': {'results': []}})
        with pytest.raises(AIError) as refused:
            tools.tool_scholar_collect({'query': 'nothing', 'sources': ['openalex']}, {'account': ''})
        assert refused.value.key == 'ai.browserScholarEmpty'


# ─── terms ───────────────────────────────────────────────────────────────


class TestTerms:
    def test_wikipedia_answers_the_lead_and_refuses_a_missing_page(self, monkeypatch):
        pages = {'zh.wikipedia.org': {'query': {'pages': {'1': {'title': '术语', 'extract': '这是一个术语的定义。'}}}}}
        _patch_json(monkeypatch, pages)
        entry = terms.SOURCES['wikipedia_zh'].fetch('术语', None, time.monotonic() + 5)
        assert entry['definition'].startswith('这是一个术语')
        assert entry['url'].endswith('/wiki/%E6%9C%AF%E8%AF%AD')

        _patch_json(monkeypatch, {'zh.wikipedia.org': {'query': {'pages': {'-1': {'missing': ''}}}}})
        assert terms.SOURCES['wikipedia_zh'].fetch('不存在', None, time.monotonic() + 5) is None

    def test_the_baike_entry_is_the_pages_own_description(self):
        class Driver:
            current_url = 'https://baike.baidu.com/item/准社会交往'

            def get(self, url):
                self.current_url = url

            def execute_script(self, script, *args):
                text = str(script or '')
                if 'readyState' in text:
                    return ['complete', self.current_url, self.current_url]
                if 'var picks' in text:
                    return {
                        'title': '准社会交往_百度百科',
                        'url': self.current_url,
                        'uri': self.current_url,
                        'text': '准社会交往（Para-social interaction）……',
                        'elements': [],
                    }
                if 'var nodes' in text:
                    return []
                if 'meta[name=description]' in text:
                    return '准社会交往指个体将传媒人物视为真实对象进行单向互动。'
                return None

        class Session:
            account = ''
            conversation_id = ''
            lock = threading.RLock()
            planted = set()
            identity = {}

            def __init__(self):
                self.driver = Driver()

            def summary(self):
                return {'anonymous': True}

        entry = terms.SOURCES['baike'].fetch('准社会交往', Session(), time.monotonic() + 5)
        assert entry['title'] == '准社会交往'
        assert entry['definition'].startswith('准社会交往指')
        assert entry['source'] == 'baike'

    def test_the_runner_returns_both_definitions_and_their_overlap(self, monkeypatch):
        _patch_json(
            monkeypatch,
            {
                'zh.wikipedia.org': {
                    'query': {'pages': {'1': {'title': '术语', 'extract': '准社会交往是一种单向的情感依恋关系。'}}}
                }
            },
        )

        class Driver:
            def __init__(self):
                self.current_url = 'https://baike.baidu.com/item/准社会交往'

            def get(self, url):
                self.current_url = url

            def execute_script(self, script, *args):
                text = str(script or '')
                if 'readyState' in text:
                    return ['complete', self.current_url, self.current_url]
                if 'var picks' in text:
                    return {
                        'title': '准社会交往_百度百科',
                        'url': self.current_url,
                        'uri': self.current_url,
                        'text': 'x',
                        'elements': [],
                    }
                if 'var nodes' in text:
                    return []
                if 'meta[name=description]' in text:
                    return '准社会交往是一种单向情感依恋。'
                return None

        class Session:
            account = ''
            conversation_id = ''
            lock = threading.RLock()
            planted = set()
            identity = {}

            def __init__(self):
                self.driver = Driver()

            def summary(self):
                return {'anonymous': True}

        got = terms.run('准社会交往', session=Session(), deadline=time.monotonic() + 5)
        assert got['count'] == 2
        assert got['similarity'] is not None and 0 < got['similarity'] <= 1
        assert [entry['source'] for entry in got['definitions']] == ['baike', 'wikipedia_zh']

    def test_a_term_nobody_has_is_refused_by_name(self, monkeypatch):
        _patch_json(monkeypatch, {'zh.wikipedia.org': {'query': {'pages': {'-1': {'missing': ''}}}}})

        class Session:
            driver = None

        with pytest.raises(BrowserError) as refused:
            terms.run('xyzzy', sources=('wikipedia_zh',), session=Session(), deadline=time.monotonic() + 5)
        assert refused.value.key == 'ai.browserTermMissing'
        assert 'xyzzy' in refused.value.params['term']
