"""Google's web results, when the network reaches it.

Measured shape of ``/search``: an organic hit is a block that contains an ``h3``; the anchor is the
heading's own link (a direct ``a`` or the ``h3``'s closest ancestor anchor). Nothing here depends on
Google's rotating class names — the heading is the stable element, and the snippet is the block's
remaining text.

Google is the source most likely to answer a consent wall or a challenge. It is offered last for a
Chinese interface and first for an English one, and a wall is reported as a refusal.
"""

from services.browser.sites.base import SearchSite, encoded

RESULT_JS = r"""
return (function () {
    function T(el) {
        if (!el) { return ''; }
        var text = (el.innerText || '').trim();
        return text || (el.textContent || '').trim();
    }
    var heads = document.querySelectorAll('#search h3, #rso h3');
    var out = [], seen = {};
    for (var i = 0; i < heads.length; i++) {
        var head = heads[i];
        var link = head.closest('a') || head.querySelector('a')
            || (head.parentElement ? head.parentElement.closest('a') : null);
        if (!link || !link.href || seen[link.href]) { continue; }
        seen[link.href] = true;
        var block = head.closest('div.g') || head.closest('div[data-hveid]') || head.parentElement;
        var whole = T(block).replace(/\s+/g, ' ');
        var title = T(head).replace(/\s+/g, ' ');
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
    var body = document.body ? (document.body.innerText || '') : '';
    return /did not match any documents|找不到和您查询的相符|没有找到/.test(body);
})();
"""

SITE = SearchSite(
    id='google',
    label='Google',
    query_url=lambda query, count: f'https://www.google.com/search?q={encoded(query)}&num={max(1, int(count))}',
    results_js=RESULT_JS,
    empty_js=EMPTY_JS,
    note='Google may answer a consent or challenge page; that is a refusal, not zero hits.',
)
