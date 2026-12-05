"""Render the operation registry into ``docs/operations/`` and refuse a stale page.

The registry (``backend/capabilities_kernel/operations.py``) is the only declaration of a verb; this
script writes the three projections a reader or a host consumes — the OpenAPI 3.1 document, the two
typed stubs and one teaching page per group. Run it after registering or changing an operation:

    python tools/gen_operations.py            # write docs/operations/
    python tools/gen_operations.py --check    # report files whose bytes are stale

``tests/unit/operations/test_operation_projection.py`` calls :func:`check`, so a declaration change
without a re-render is a red gate, never a document that quietly describes last week's arguments.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / 'backend') not in sys.path:
    sys.path.insert(0, str(ROOT / 'backend'))

DOCS = ROOT / 'docs' / 'operations'


def _register() -> None:
    from surfaces import register_all

    register_all()


def render() -> dict[Path, str]:
    """Every generated file, keyed by its path in the checkout."""
    from surfaces import spec

    _register()
    pages: dict[Path, str] = {
        DOCS / 'openapi.json': json.dumps(spec.openapi(), ensure_ascii=False, indent=2, sort_keys=False) + '\n',
        DOCS / 'README.md': spec.docs_index(),
        DOCS / 'coverage.md': spec.coverage_page(),
        DOCS / 'sdk' / 'cixi_operations.pyi': spec.python_stub(),
        DOCS / 'sdk' / 'cixi-operations.d.ts': spec.typescript(),
    }
    for group, markdown in spec.skill_files().items():
        pages[DOCS / 'skills' / f'{group}.md'] = markdown
    return pages


def write() -> list[Path]:
    written = []
    for path, text in render().items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8', newline='\n')
        written.append(path)
    return written


def check() -> list[str]:
    """Files whose committed bytes differ from the current registry (empty means fresh)."""
    stale = []
    for path, text in render().items():
        relative = path.relative_to(ROOT).as_posix()
        if not path.is_file():
            stale.append(f'{relative}: missing')
            continue
        if path.read_text(encoding='utf-8') != text:
            stale.append(f'{relative}: stale')
    return stale


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='report stale files instead of writing')
    args = parser.parse_args(argv)
    if args.check:
        stale = check()
        for line in stale:
            print(line)
        return 1 if stale else 0
    for path in write():
        print(path.relative_to(ROOT).as_posix())
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
