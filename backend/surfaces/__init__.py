"""External surfaces over the operation registry: CLI, MCP and OpenAPI share one declaration."""

from __future__ import annotations


def register_all() -> None:
    """Register every hand-written operation, once.

    The tool-backed operations come from ``ai.tools.TOOLS`` through ``tool_operations``; the two
    handwritten modules add the verbs with no internal tool. Every surface calls this instead of
    keeping its own list: the CLI, the MCP server and the built-in assistant's toolset must see the
    same registry, or the same capability would exist in one surface and not the others.
    """
    from surfaces import academic, product, project, tool_operations

    tool_operations.register_tool_operations()
    project.register_project_operations()
    product.register_product_operations()
    academic.register_academic_operations()
    # One policy hook: a panel owns the operations it declares, so disabling it withdraws them from
    # every surface (CLI/MCP/HTTP/panel) rather than only hiding a surface. Installed here because
    # this is the one call every host makes before it can dispatch an operation.
    from panel_host.access import install_gate

    install_gate()
