"""The committed assistant-ui bundle says which sources built it, and they must still match."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[3]
UI = ROOT / 'ai_ui'
BUILT = ROOT / 'backend' / 'static' / 'ai2'


def _source_hash() -> tuple[str, int]:
    digest = hashlib.sha256()
    files = sorted(
        (path for path in (UI / 'src').rglob('*') if path.is_file()),
        key=lambda path: path.relative_to(UI).as_posix(),
    )
    for path in files:
        digest.update(path.relative_to(UI).as_posix().encode())
        digest.update(path.read_bytes())
    for name in ('package.json', 'package-lock.json'):
        digest.update(name.encode())
        digest.update((UI / name).read_bytes())
    return digest.hexdigest(), len(files)


def test_the_built_bundle_matches_the_sources_it_ships():
    manifest = BUILT / 'build.json'
    assert manifest.is_file(), 'the /ai2 bundle has no build manifest; run `cd ai_ui && npm run build`'
    recorded = json.loads(manifest.read_text(encoding='utf-8'))
    current, count = _source_hash()
    assert recorded['files'] == count
    assert recorded['hash'] == current, 'ai_ui/src changed after the last build; run `npm run build`'
