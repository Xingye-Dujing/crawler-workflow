"""A named refusal for the document/viewer surface."""

from __future__ import annotations


class DocumentError(ValueError):
    """``code`` is the stable key the panel shows; ``status`` is the HTTP answer."""

    def __init__(self, code: str, status: int = 400, **params):
        self.code = str(code)
        self.status = int(status)
        self.params = dict(params)
        super().__init__(self.code)
