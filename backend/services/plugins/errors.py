"""A named refusal for the plugin domain, shared by the store and the HTTP layer."""

from __future__ import annotations

from i18n import t


class PluginError(ValueError):
    """A refusal with a stable key; ``as_dict`` is the envelope the panel already parses."""

    def __init__(self, key: str, kind: str = 'refused', detail: str = ''):
        self.key = str(key)
        self.kind = str(kind)
        self.detail = str(detail or '')
        super().__init__(t(self.key, detail=self.detail) if self.detail else t(self.key))

    def as_dict(self) -> dict:
        return {'ok': False, 'kind': self.kind, 'error': str(self), 'key': self.key, 'detail': self.detail}
