"""The search sources this build offers, one module per site.

Adding an engine is one file plus one line in ``MODULES`` — never a branch in
:mod:`services.browser.search`. The order below is what ``auto`` resolves against: a Chinese-language
turn starts with Bing and Baidu, an English one with Google. It is a preference, not a promise: each
source is tried in that order and a failure moves to the next one with the reason recorded.
"""

from services.browser.sites import baidu, bing, google

MODULES = (bing, baidu, google)

SITES = {module.SITE.id: module.SITE for module in MODULES}

#: The sources ``auto`` tries, most-appropriate first, per interface language.
ORDER = {
    'zh': ('bing', 'baidu', 'google'),
    'en': ('google', 'bing', 'baidu'),
}


def order_for(lang: str) -> tuple:
    """The source ids to try for *lang*, defaulting to the Chinese order for any unknown code."""
    key = 'zh' if str(lang or '').lower().startswith('zh') else 'en'
    return ORDER[key]


def site(site_id: str):
    """One source by id, or ``None`` — the caller decides how to refuse an unknown name."""
    return SITES.get(str(site_id or '').strip().lower())
