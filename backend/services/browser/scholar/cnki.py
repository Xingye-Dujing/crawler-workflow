"""CNKI through the crawler this product has already measured, not a second set of selectors.

The 知网 result page, its per-page 全选, the RefWorks export window and the site's 500-record ceiling
were measured once and live in :mod:`crawlers.platforms.cnki.crawler`. Copying those selectors into a
research adapter would be a second claim about the same page, and the two would drift the first time
the site re-skins itself.

So this source builds that crawler on a THROWAWAY profile with the saved 知网 login planted, asks for a
bounded number of records, and reads what it collected. It is deliberately strict about the one thing
it cannot fake: without a saved login the export flow refuses an anonymous session, so a missing jar
is a refusal to save the login first rather than a browser launch that was always going to fail.
"""

from services.browser.scholar.base import CANONICAL, OPTIONAL, ScholarSource, row


def fetch(query: str, limit: int, _year_from: int, _deadline: float, account: str) -> list:
    from crawlers import crawler_class
    from services.browser import cookies
    from services.browser.errors import BrowserError

    jar = cookies.jar_path('cnki', account)
    if not jar:
        raise BrowserError('ai.browserScholarLogin', kind='capability', source='cnki')
    crawler_class_ = crawler_class('cnki')
    crawler = crawler_class_(headless=True, cookie_path=jar, profile_dir=None, for_login=False)
    try:
        crawler.search(str(query or '').strip(), target_count=max(1, min(50, int(limit or 10))))
        found = crawler.results()
    except ValueError as exc:
        # The crawler's own refusals (needs a login, a verification page, no page arrived) are already
        # sentences the user can act on; this keeps them and names the source they belong to.
        raise BrowserError('ai.browserScholarSource', kind='capability', source='cnki', detail=str(exc)[:200]) from exc
    finally:
        crawler.close()
    rows = []
    for item in found or ():
        if not isinstance(item, dict):
            continue
        record = row(**{key: value for key, value in item.items() if key in CANONICAL or key in OPTIONAL})
        record['格式'] = record['格式'] or 'CNKI'
        rows.append(record)
    return rows


SOURCE = ScholarSource(
    id='cnki',
    label='中国知网',
    fetch=fetch,
    note='Needs a saved 知网 login; the year floor is applied after the export, not by the site.',
)
