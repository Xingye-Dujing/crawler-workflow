"""MCP server over stdio for 采析绘. Thin wrapper over ``services.mcp``.

Run it from the repository root: ``python tools/mcp_server.py``. The tool list is the assistant's
own registry (see ``docs/mcp.md``); ``services.mcp`` also answers ``POST /api/mcp`` for a client
that cannot start a local process.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'backend') not in sys.path:
    sys.path.insert(0, str(ROOT / 'backend'))


def main() -> int:
    from services.mcp import serve

    serve(sys.stdin, sys.stdout)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
