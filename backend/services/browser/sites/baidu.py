"""Baidu's web results.

Measured shape of ``/s``: every hit is a ``.c-container`` inside ``#content_left`` (Baidu mixes
``.result`` and ``.result-op`` under it, which is why the container class is the stable handle). The
title is the first ``a`` with text, and the snippet is whatever text the container shows besides the
title — Baidu renames its abstract class often, so nothing here depends on that name.
"""

from services.browser.sites.base import SearchSite, encoded

RESULT_JS = r"""
return (function () {
    function T(el) {
        if (!el) { return ''; }
        var text = (el.innerText || '').trim();
        return text || (el.textContent || '').trim();
    }
    var rows = document.querySelectorAll('#content_left .c-container');
    var out = [];
    for (var i = 0; i < rows.length; i++) {
        var links = rows[i].querySelectorAll('a');
        var link = null;
        for (var j = 0; j < links.length; j++) {
            if (T(links[j])) { link = links[j]; break; }
        }
        if (!link || !link.href) { continue; }
        var whole = T(rows[i]).replace(/\s+/g, ' ');
        var title = T(link).replace(/\s+/g, ' ');
        out.push({
            title: title,
            url: link.href,
            snippet: whole.replace(title, '').trim().slice(0, 400)
        });
    }
    return out;
})();
"""

EMPTY_JS = r"""
return (function () {
    var plate = document.querySelector('#content_left .nors, #content_left .no-result, .nors');
    return !!plate;
})();
"""

SITE = SearchSite(
    id='baidu',
    label='百度',
    query_url=lambda query, count: f'https://www.baidu.com/s?wd={encoded(query)}&rn={max(1, int(count))}',
    results_js=RESULT_JS,
    empty_js=EMPTY_JS,
    note='Baidu answers a verification page to unfamiliar sessions; that is a refusal, not zero hits.',
)
