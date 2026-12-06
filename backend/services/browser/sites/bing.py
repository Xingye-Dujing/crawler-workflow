"""Bing's web results.

Measured shape of ``/search``: organic hits are ``#b_results > li.b_algo``; the title link is the
first ``h2 a``; the snippet is the caption paragraph. ``#b_results .b_no`` is Bing's own "there are
no results" plate, which is the one thing that licenses an empty answer.
"""

from services.browser.sites.base import SearchSite, encoded

RESULT_JS = r"""
(function () {
    var rows = document.querySelectorAll('#b_results > li.b_algo');
    var out = [];
    for (var i = 0; i < rows.length; i++) {
        var link = rows[i].querySelector('h2 a');
        if (!link) { continue; }
        var caption = rows[i].querySelector('.b_caption p, .b_algoSlug, p');
        out.push({
            title: (link.innerText || '').trim(),
            url: link.href || '',
            snippet: caption ? (caption.innerText || '').trim().slice(0, 400) : ''
        });
    }
    return out;
})();
"""

EMPTY_JS = r"""
(function () {
    var plate = document.querySelector('#b_results .b_no, #b_results .b_algo-empty');
    return !!plate;
})();
"""

SITE = SearchSite(
    id='bing',
    label='Bing',
    query_url=lambda query, count: f'https://www.bing.com/search?q={encoded(query)}&count={max(1, int(count))}',
    results_js=RESULT_JS,
    empty_js=EMPTY_JS,
    note='Bing may answer a challenge page instead of results; that is a refusal, not zero hits.',
)
