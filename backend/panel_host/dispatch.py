"""Panel action dispatch: one door from a surface click to the operation registry.

Nothing here re-implements a permission or an approval. The panel's declared resources/actions say
what it may call; the kernel's ``operations.run`` is still the one gate that audits and consents.
"""

from __future__ import annotations

from capabilities_kernel import operations
from capabilities_kernel.operations import OperationError

from panel_host import access, catalog


class PanelRefusalError(Exception):
    """A named refusal the HTTP layer renders as ``{ok: false, key}``."""

    def __init__(self, code: str, status: int = 400, detail: str = ''):
        self.code = str(code)
        self.status = int(status)
        self.detail = str(detail or '')
        super().__init__(self.code)


def call(
    account: str,
    panel_id: str,
    operation_id: str,
    args: dict | None = None,
    confirm: bool = False,
    environment: dict | None = None,
) -> dict:
    found = catalog.find(account, panel_id, environment or access.environment())
    if found is None:
        raise PanelRefusalError('panel.unknown', 404, panel_id)
    manifest, entry = found
    if entry.get('withheld'):
        raise PanelRefusalError('panel.disabled', 409, panel_id)

    identifier = str(operation_id or '')
    if identifier in manifest.resources:
        read_only = True
    elif identifier in manifest.actions:
        read_only = False
    else:
        raise PanelRefusalError('panel.operationNotOffered', 400, identifier)

    operation = operations.get(identifier)
    if operation is None:
        raise PanelRefusalError('panel.operationMissing', 500, identifier)
    if bool(operation.annotations.get('readOnlyHint')) != read_only:
        raise PanelRefusalError('panel.operationMismatch', 400, identifier)

    missing = set(operation.permissions) - set(manifest.permissions)
    if missing:
        raise PanelRefusalError('panel.permission', 403, missing.pop())
    if not isinstance(args or {}, dict):
        raise PanelRefusalError('panel.arguments', 400)
    if operation.approval and not confirm:
        # The click on a confirmation card is the human's consent; a programmatic POST without it
        # is not. The UI shows what will run (including the exact git argv) before sending this.
        raise PanelRefusalError('panel.confirmRequired', 409, identifier)

    ctx = {
        'account': account,
        'caller': 'panel',
        'panel': panel_id,
        'approved': bool(confirm),
    }
    try:
        return operations.run(operation, dict(args or {}), ctx)
    except OperationError as exc:
        raise PanelRefusalError(exc.code, exc.status, exc.message) from exc
