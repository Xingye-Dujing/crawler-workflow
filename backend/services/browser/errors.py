"""The refusal type this package raises, and the reason it is not ``ai.errors.AIError``.

A domain service may not import the assistant's error type: ``ai.tools`` imports this package, so
the dependency only ever points one way. The tool layer maps ``BrowserError`` onto ``AIError`` in one
place, which is also where the HTTP/SSE kind is chosen — a refusal here names the translation key,
not the transport's vocabulary.
"""


class BrowserError(ValueError):
    """A named refusal: a translation key plus the parameters that sentence needs."""

    def __init__(self, key: str, kind: str = 'capability', **params):
        self.key = key
        self.kind = kind
        self.params = params
        super().__init__(key)
