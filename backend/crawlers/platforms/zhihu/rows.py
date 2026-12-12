"""What zhihu's own payloads mean: an address token, an item's kind, the link it implies.

The crawler answers "how do I read this page" (open, wait, expand, scroll); this module answers
"what does this value say", and every rule here was measured on a value rather than on an
interaction. They live apart for the reason weibo's do: the search card, the profile row and a
pasted single-item link all read the same ``data-zop`` tracking payload, and one module owning what
it means is what keeps those three modes from disagreeing about the author, the kind or the address.

No driver is needed to exercise any of it — ``data-zop`` arrives as text.
"""

import json


def profile_token(value: str) -> str:
    """``zshu-83`` / ``@zshu-83`` / a pasted profile link → the profile token.

    The token cannot be derived from what the crawler already reads: measured on an
    answer permalink, the page carries 86 anchors and **not one** of them is a
    ``/people/`` link, so a display name is all a row can offer. That is why the
    panel asks for a profile link or the token at its end rather than for a name to
    search for — the search-by-name route would be a second, weaker opinion about
    who the user meant.
    """
    text = str(value or '').strip()
    if not text:
        return ''
    if '/people/' in text:
        tail = text.split('/people/', 1)[-1]
        for cut in ('?', '#', '/'):
            tail = tail.split(cut)[0]
        return tail.strip()
    if '://' in text or text.startswith('/'):
        # Some other page's address (an answer or question link is what the
        # clipboard usually holds). There is no token in it, and inventing one
        # would open /people/https: and report an empty profile as if the author
        # had published nothing — refuse with the actionable message instead.
        return ''
    return text.lstrip('@').strip('/').split('/')[0]


def item_meta(raw: str) -> dict:
    """The ``data-zop`` JSON a content item carries, or ``{}``.

    It is the site's own tracking payload — ``authorName`` / ``itemId`` / ``title``
    / ``type`` — and on a profile page it is the only place the author's name is
    spelled out as data instead of as markup.
    """
    try:
        parsed = json.loads(str(raw or ''))
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


#: ``data-zop``'s kind → the 分类 label. Two vocabularies are the site's, not ours:
#: the search page names a card through ``data-za-detail-view-path-module``
#: (``AnswerItem``) while the row's own tracking payload says ``answer``.
KIND_LABELS = {'answer': '回答', 'article': '文章', 'zvideo': '视频', 'question': '提问'}


def item_link(meta: dict) -> str:
    """The address of an item, built from the kind and id the page itself names."""
    item_id = str((meta or {}).get('itemId') or '')
    kind = str((meta or {}).get('type') or '')
    question = str((meta or {}).get('questionId') or '')
    if not item_id:
        return ''
    if kind == 'answer' and question:
        return f'https://www.zhihu.com/question/{question}/answer/{item_id}'
    if kind == 'answer':
        return f'https://www.zhihu.com/answer/{item_id}'
    if kind == 'article':
        return f'https://www.zhihu.com/p/{item_id}'
    return ''
