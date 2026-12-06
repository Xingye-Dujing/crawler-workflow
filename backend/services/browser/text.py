"""Source text turned into words, for every research source that quotes a page.

JATS abstracts, Atom titles and a page's own innerText all arrive as markup or as a blob. Every caller
wants the same three things — tags gone, whitespace folded, a cap — and a second copy of this rule is
how two sources end up quoting the same paper differently.
"""

from __future__ import annotations

import re

_TAGS = re.compile(r'<[^>]+>')


def plain(value, limit: int = 2000) -> str:
    """Markup stripped, whitespace folded, answer capped at *limit* characters."""
    text = _TAGS.sub(' ', str(value or ''))
    text = re.sub(r'\s+', ' ', text).strip()
    return text[:limit]
