"""Point git at the repository's hooks. Run once per checkout: ``python tools/install_hooks.py``.

The hook lives in `.githooks/` rather than `.git/hooks/` so it is versioned and reviewed with the
standard it enforces. Git honours it on Windows through its bundled shell.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def main() -> int:
    try:
        subprocess.run(
            ['git', 'config', 'core.hooksPath', '.githooks'],
            cwd=REPO,
            check=True,
            stdout=subprocess.DEVNULL,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        print(f'could not configure core.hooksPath: {exc}', file=sys.stderr)
        return 1
    print('core.hooksPath -> .githooks (pre-commit runs tools/check_cleanliness.py --staged)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
