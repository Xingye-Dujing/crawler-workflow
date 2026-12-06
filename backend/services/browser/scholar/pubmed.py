"""PubMed: two E-utilities calls, no key, biomedical coverage.

Documented flow: ``esearch.fcgi`` (``db=pubmed``, ``term``, ``retmode=json``) answers PMIDs, then
``efetch.fcgi`` (``retmode=xml``) answers the records. The XML is read by tag under the
``PubmedArticleSet`` root; a record may omit the volume, the pages or the abstract, and each of those
degrades to blank rather than failing the whole page.

The year floor is expressed in PubMed's own tag syntax (``("2019"[dp] : "3000"[dp])``) so the server
does the filtering instead of this module discarding rows after the fact.
"""

from __future__ import annotations

import xml.etree.ElementTree as ElementTree

from services.browser import http
from services.browser.scholar.base import ScholarSource, row, year_of
from services.browser.text import plain

ESEARCH = 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi'
EFETCH = 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi'


def fetch(query: str, limit: int, year_from: int, _deadline: float, _account: str) -> list:
    count = max(1, min(50, int(limit or 10)))
    term = str(query or '').strip()
    if int(year_from or 0) > 0:
        term = f'({term}) AND ("{int(year_from)}"[dp] : "3000"[dp])'
    found = http.json_of('pubmed', ESEARCH, {'db': 'pubmed', 'term': term, 'retmode': 'json', 'retmax': count})
    ids = [str(value) for value in ((found.get('esearchresult') or {}).get('idlist') or []) if value]
    if not ids:
        return []
    body = http.text_of('pubmed', EFETCH, {'db': 'pubmed', 'id': ','.join(ids), 'retmode': 'xml'})
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError as exc:
        from services.browser.errors import BrowserError

        raise BrowserError(
            'ai.browserScholarSource', kind='bad_response', source='pubmed', detail='not PubMed XML'
        ) from exc
    return [to_row(article) for article in root.findall('PubmedArticle')]


def _text(node, path: str, limit: int = 400) -> str:
    found = node.find(path) if node is not None else None
    return plain(found.text, limit) if found is not None and found.text else ''


def _abstract(article) -> str:
    parts = []
    for node in article.findall('Abstract/AbstractText'):
        text = plain(node.text, 2000)
        label = str(node.get('Label') or '').strip()
        if text:
            parts.append(f'{label}: {text}' if label else text)
    return '\n'.join(parts)[:4000]


def _authors(article) -> str:
    names = []
    for author in article.findall('AuthorList/Author'):
        last = _text(author, 'LastName', 80)
        first = _text(author, 'ForeName', 80)
        collective = _text(author, 'CollectiveName', 120)
        name = f'{last}, {first}' if last and first else last or collective
        if name:
            names.append(name)
    return '; '.join(names[:20])


def to_row(article) -> dict:
    citation = article.find('MedlineCitation') if article is not None else None
    body = citation.find('Article') if citation is not None else None
    journal = body.find('Journal') if body is not None else None
    issue = journal.find('JournalIssue') if journal is not None else None
    pub_date = issue.find('PubDate') if issue is not None else None
    doi = ''
    for node in article.findall('PubmedData/ArticleIdList/ArticleId'):
        if str(node.get('IdType') or '') == 'doi':
            doi = plain(node.text, 200)
            break
    volume = _text(issue, 'Volume', 40)
    number = _text(issue, 'Issue', 40)
    pages = _text(body, 'Pagination/MedlinePgn', 60)
    return row(
        记录ID=_text(citation, 'PMID', 40),
        题名=_text(body, 'ArticleTitle', 600),
        作者=_authors(body) if body is not None else '',
        作者单位='; '.join(plain(node.text, 200) for node in body.findall('AffiliationInfo/Affiliation') if node.text)
        if body is not None
        else '',
        来源期刊=_text(journal, 'Title', 200),
        年份=year_of(_text(pub_date, 'Year', 8) or _text(pub_date, 'MedlineDate', 20)),
        卷=volume,
        期=number,
        页码=pages,
        关键词='; '.join(plain(node.text, 80) for node in citation.findall('KeywordList/Keyword') if node.text)
        if citation is not None
        else '',
        摘要=_abstract(body) if body is not None else '',
        DOI=doi,
        格式='PubMed',
    )


SOURCE = ScholarSource(
    id='pubmed',
    label='PubMed',
    fetch=fetch,
    note='Biomedical index; a record without an abstract is the publisher’s answer, not a read failure.',
)
