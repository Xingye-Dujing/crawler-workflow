"""Run the operation CLI from a source checkout: ``python tools/cixi.py <group> <verb> ...``.

A packaged desktop build ships the same module; this wrapper only puts ``backend/`` on the path and
is the command a WorkBuddy ``cli.json`` or a Codex skill can call today.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'backend') not in sys.path:
    sys.path.insert(0, str(ROOT / 'backend'))


def main() -> int:
    from surfaces.cli import main as cli_main

    return cli_main(sys.argv[1:])


if __name__ == '__main__':
    raise SystemExit(main())
