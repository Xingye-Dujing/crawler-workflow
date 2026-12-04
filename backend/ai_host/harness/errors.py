"""The harness's own refusal type: the panel parses a payload, not an exception class.

The API used to catch the old engine's ``WorkspaceError``. Once that import is gone, the seam needs a
product-owned type with the same two serialisations, so a route can keep calling ``.to_dict()`` and an
older card that reads ``.as_dict()`` keeps working.
"""

from __future__ import annotations


class HarnessError(Exception):
    def __init__(
        self, message: str = '', *, kind: str = 'error', key: str = '', status: int = 0, detail: str = '', **fields
    ):
        self.message = str(message or '')
        self.kind = str(kind or 'error')
        self.key = str(key or '')
        self.status = int(status or 0)
        self.detail = str(detail or '')
        self.fields = fields
        super().__init__(self.message)

    def to_dict(self) -> dict:
        payload = {'ok': False, 'error': self.message, 'kind': self.kind}
        if self.key:
            payload['key'] = self.key
        if self.status:
            payload['status'] = self.status
        if self.detail:
            payload['detail'] = self.detail
        payload.update({name: value for name, value in self.fields.items() if value is not None})
        return payload

    def as_dict(self) -> dict:
        return self.to_dict()


def register_errors(blueprint, responder) -> None:
    """Wire the product refusal into a Flask blueprint without importing Flask here."""
    blueprint.register_error_handler(HarnessError, responder)
