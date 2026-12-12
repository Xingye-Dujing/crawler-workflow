"""帖子正文: walking a user-supplied list of post links, one page per row.

Four platforms offer this shape (小红书, 知乎, 微博, 抖音) and the differences between them are
entirely inside the platform's own :meth:`~crawlers.core.crawler.Crawler.get_detail` — the reader a
single pasted URL already uses. Everything else is identical: the order the user gave, one page open
per link with a human pause between them, a position-only cursor, and the two lines of console that
say which link is in flight and which one answered nothing.

It lives here rather than in each crawler because the loop was open-coded twice (小红书's
``posts_body``, 微信's article list) and every further platform would have paid for a third copy —
including its own version of the cursor rule, which is the one part that must not vary.
"""

import logging

from crawlers.core.crawler import as_index
from crawlers.core.faults import CrawlerStopped
from crawlers.engine import pacing
from i18n import t

logger = logging.getLogger(__name__)


def walk_links(crawler, urls, resume: dict) -> list:
    """Open each link in turn and file the row ``crawler.get_detail`` answers for it.

    ``resume`` carries ``url_index`` — a POSITION, never the link list (§6 U5): the links are the
    node's own textarea and are re-read every attempt, so a stored copy could only smuggle a stale
    "already saw this" that hides a re-crawl.

    A link that answers no row is a HOLE, not the end: it is named, its row is lost, and the cursor
    stops advancing past it (``done`` keeps counting) so 继续 re-enters exactly that link while this
    pass carries on with the links after it — one dead post must not cost the rest of the list.

    A latched login wall / 风控 is the other answer: every remaining link would meet the same page,
    so the walk stops and leaves ``links_left`` behind. The executor reads it to settle the node as a
    refused session rather than as a legitimately short table (a link list has no target count of
    its own, so "short" can never be measured any other way).
    """
    links = [str(url).strip() for url in (urls or []) if str(url).strip()]
    start = as_index(resume.get('url_index'))
    total = len(links)
    if crawler.collected():
        logger.info(t('crawl.resume_have', n=crawler.collected()))
    logger.info(t('crawl.postBody.start', n=total))
    crawler.links_left = total
    crawler.mark_position(url_total=total, url_index=start, done=crawler.collected())
    unproven = False
    for idx, url in enumerate(links, start=1):
        if idx <= start:
            continue
        if crawler.may_stop():
            raise CrawlerStopped(t('crawl.stopped'))
        if idx > start + 1:
            # One page per link is exactly the shape 小红书 measured its rate limiter on, so the
            # pause belongs between page OPENS — and never before the first one of a pass, which a
            # resumed cursor already paid for.
            pacing.between_pages()
        logger.info(t('crawl.postBody.processing', i=idx, total=total, url=url))
        row = _read(crawler, url)
        if row:
            crawler.emit(row)
        else:
            unproven = True
            logger.warning(t('crawl.postBody.empty', url=url))
        if unproven:
            crawler.mark_position(done=crawler.collected())
        else:
            crawler.mark_position(url_index=idx, done=crawler.collected())
        crawler.links_left = total - idx
        if crawler.login_wall or crawler.risk_blocked:
            break
    logger.info(t('crawl.postBody.done', n=crawler.collected(), total=total))
    return crawler.results()


def _read(crawler, url: str):
    """One link's row, with a failure isolated to that link.

    A platform's reader already names what it can (a dead note, a captcha'd video); what escapes it
    is this walk's to contain, and a stop is re-raised rather than swallowed — a kill that lands
    inside a page read must leave as 被停止, not as "this link was empty".
    """
    try:
        return crawler.get_detail(url)
    except Exception as e:
        if isinstance(e, CrawlerStopped):
            raise
        logger.error(t('crawl.postBody.error', err=e), exc_info=True)
        return None
