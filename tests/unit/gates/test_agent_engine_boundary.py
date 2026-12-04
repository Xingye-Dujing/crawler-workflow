"""The agent engine is a dependency of the harness layer only, and the previous one is gone.

ADR-006 moved the engine to LangGraph + Deep Agents. The boundary that makes that a one-layer swap
still needs a written rule: only ``ai_host/`` may import the engine, so the domain (tools, skills,
nodes, services) can be tested and reused without a model runtime. The old ``agent_workspace``
package is deleted and may never come back.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[3]
BACKEND = ROOT / 'backend'

#: The engine distributions the harness layer owns. Prefix matching covers ``langchain_core``,
#: ``langgraph.checkpoint...`` and the provider transports.
ENGINE_PREFIXES = ('deepagents', 'langgraph', 'langchain')

#: The one layer allowed to know the engine exists.
ENGINE_LAYER = 'ai_host/'


def _names(tree: ast.AST):
    """Every module name this file imports, however it spells the import."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield alias.name
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            yield node.module


def _importers(prefixes: tuple[str, ...], root: Path = BACKEND) -> set[str]:
    """Files importing one of ``prefixes``; a comment that names it is documentation, not an import."""
    found = set()
    for path in root.rglob('*.py'):
        if '__pycache__' in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding='utf-8', errors='ignore'), filename=str(path))
        if any(name == prefix or name.startswith(prefix + '.') for name in _names(tree) for prefix in prefixes):
            found.add(path.relative_to(root).as_posix())
    return found


def test_only_the_harness_layer_imports_the_engine():
    outside = sorted(path for path in _importers(ENGINE_PREFIXES) if not path.startswith(ENGINE_LAYER))
    assert not outside, f'these files imported the agent engine outside {ENGINE_LAYER}: {outside}'


def test_the_old_engine_is_gone():
    assert _importers(('agent_workspace',)) == set(), 'the deleted agent_workspace package came back'


def test_the_domain_layer_is_engine_neutral():
    domain = {
        path for path in _importers(ENGINE_PREFIXES) if path.startswith(('ai/', 'services/', 'nodes/', 'engine/'))
    }
    assert not domain, f'the domain must not know the agent engine: {sorted(domain)}'


def test_the_gate_can_fail(tmp_path):
    """A synthetic import must be found, or this gate only prints green."""
    (tmp_path / 'api').mkdir()
    (tmp_path / 'api' / 'leak.py').write_text('import deepagents\n', encoding='utf-8')
    (tmp_path / 'ai_host').mkdir()
    (tmp_path / 'ai_host' / 'ok.py').write_text('from langgraph.types import Command\n', encoding='utf-8')

    importers = _importers(ENGINE_PREFIXES, tmp_path)

    assert importers == {'api/leak.py', 'ai_host/ok.py'}
