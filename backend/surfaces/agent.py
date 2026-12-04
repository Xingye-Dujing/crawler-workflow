"""The built-in assistant's toolset: the product's ToolSpecs plus the operations marked ``internal``.

ADR-009's rule is that the built-in agent and the outside hosts must not fork into two vocabularies.
They already share every handler (an operation is a projection of a ``ToolSpec``), so the only names
the assistant could miss are the ones with no internal tool: the open project's status/boundary and
the audit ledger. Those operations carry ``surface=('…','internal')`` and are projected here under
their id (``project.status`` → ``project_status``), so adding a surface later cannot leave the
assistant behind.

An internal-marked operation is NOT pre-approved: it still passes ``operations.run``'s gate. That is
deliberate — the assistant's own consent comes from ``request_approval`` on a tool it already has;
a new internal-marked WRITE would answer ``approval.required`` here until someone decides how that
card maps onto it. Today only reads are marked.
"""

from __future__ import annotations


def _handler(operation):
    def call(args: dict, ctx: dict) -> dict:
        from capabilities_kernel import operations

        context = dict(ctx or {})
        context['caller'] = 'internal'
        return operations.run(operation, args if isinstance(args, dict) else {}, context)

    return call


def internal_tools() -> dict:
    """``{name: ToolSpec}`` for every tool the built-in assistant may call, from the two declarations."""
    from ai.tools import TOOLS
    from ai.types import ToolSpec
    from capabilities_kernel import operations

    from surfaces import register_all

    register_all()
    specs = dict(TOOLS)
    taken = set(specs)
    for operation in operations.all_operations():
        if 'internal' not in operation.surface:
            continue
        name = operation.id.replace('.', '_')
        if name in taken:
            # A product tool with this name already reaches the assistant; the operation is the same
            # capability and must not be offered twice under a second description.
            continue
        specs[name] = ToolSpec(
            name=name,
            description=operation.description,
            parameters=operation.input_schema,
            handler=_handler(operation),
            permission=str(operation.permissions[0]) if operation.permissions else 'read:project',
        )
        taken.add(name)
    return specs
