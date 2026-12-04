"""The cleanliness standard is a gate, not a habit (``docs/cleanliness.md``).

This case runs the same implementation the pre-commit hook and CI run, against the real tracked
tree. A green result means: no tracked cache/build/editor file, no broken doc link, no unreachable
prose doc, no overlong or duplicate doc, no unused declaration and no undeclared import, and no
root-level working residue.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[3]


def _tool():
    import sys

    path = REPO / 'tools' / 'check_cleanliness.py'
    spec = importlib.util.spec_from_file_location('check_cleanliness_probe', path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_the_checkout_meets_every_standard():
    report = _tool().run()
    detail = '; '.join(f'{rule}: {items}' for rule, items in sorted(report.violations.items()))
    assert report.ok(), f'project hygiene violations: {detail}'


def test_a_tracked_cache_is_reported():
    report = _tool().Report()
    _tool().check_artifacts(['backend/__pycache__/x.cpython-311.pyc'], report, 'tracked artifact')
    assert report.violations['tracked artifact'] == [
        'backend/__pycache__/x.cpython-311.pyc (cache/build/editor artifact)'
    ]


def test_a_broken_link_is_reported(tmp_path, monkeypatch):
    tool = _tool()
    (tmp_path / 'docs').mkdir()
    (tmp_path / 'docs' / 'a.md').write_text('[missing](gone.md)\n', encoding='utf-8')
    monkeypatch.setattr(tool, 'REPO', tmp_path)
    report = tool.Report()
    tool._doc_links('docs/a.md', report)
    assert any('gone.md' in item for item in report.violations['broken doc link'])


def test_a_resolving_link_passes(tmp_path, monkeypatch):
    tool = _tool()
    (tmp_path / 'docs').mkdir()
    (tmp_path / 'docs' / 'a.md').write_text('[b](b.md)\n', encoding='utf-8')
    (tmp_path / 'docs' / 'b.md').write_text('# B\n', encoding='utf-8')
    monkeypatch.setattr(tool, 'REPO', tmp_path)
    report = tool.Report()
    assert tool._doc_links('docs/a.md', report) == ['docs/b.md']
    assert report.ok()


def test_clean_removes_checkout_caches_but_not_dependency_trees(tmp_path, monkeypatch):
    tool = _tool()
    monkeypatch.setattr(tool, 'REPO', tmp_path)
    cache = tmp_path / 'backend' / '__pycache__'
    cache.mkdir(parents=True)
    (cache / 'x.pyc').write_bytes(b'x')
    dependency = tmp_path / '.venv' / 'lib' / '__pycache__'
    dependency.mkdir(parents=True)
    report = tool.Report()
    tool.clean(report)
    assert not cache.exists(), 'the checkout cache is what --clean is for'
    assert dependency.exists(), 'a dependency tree is not a project cache'
