"""Host bundles are generated from one source; a hand-edited copy is the failure mode."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[3]


def _tool():
    path = REPO / 'tools' / 'gen_host_bundles.py'
    spec = importlib.util.spec_from_file_location('gen_host_bundles_probe', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_host_bundle_is_generated(tmp_path):
    tool = _tool()
    written = tool.generate(tmp_path)
    assert {path.name for path in written} == {'codex', 'workbuddy', 'kimi', 'claude', 'chatgpt'}
    assert (tmp_path / 'README.md').is_file()


def test_workbuddy_points_at_the_real_stdio_server(tmp_path):
    tool = _tool()
    tool.generate(tmp_path, ('workbuddy',))
    entry = json.loads((tmp_path / 'workbuddy' / 'mcp.json').read_text(encoding='utf-8'))['mcpServers']['caixihui']
    assert Path(entry['command']).is_file()
    assert Path(entry['args'][0]).is_file()
    meta = json.loads((tmp_path / 'workbuddy' / 'connector-meta.json').read_text(encoding='utf-8'))
    assert meta['id'] == 'caixihui' and meta['name']
    skill = (tmp_path / 'workbuddy' / 'skills' / 'caixihui' / 'SKILL.md').read_text(encoding='utf-8')
    assert skill.startswith('---\nname: caixihui') and 'cixi' in skill


def test_codex_kimi_and_claude_carry_a_working_mcp_entry(tmp_path):
    tool = _tool()
    tool.generate(tmp_path, ('codex', 'kimi', 'claude'))
    toml = (tmp_path / 'codex' / 'mcp.toml').read_text(encoding='utf-8')
    assert '[mcp_servers.caixihui]' in toml and 'mcp_server.py' in toml
    kimi = json.loads((tmp_path / 'kimi' / 'kimi.plugin.json').read_text(encoding='utf-8'))
    assert Path(kimi['mcpServers']['caixihui']['args'][0]).is_file()
    claude = json.loads((tmp_path / 'claude' / '.mcp.json').read_text(encoding='utf-8'))
    assert Path(claude['mcpServers']['caixihui']['command']).is_file()


def test_the_chatgpt_bundle_names_the_tunnel_requirement(tmp_path):
    tool = _tool()
    tool.generate(tmp_path, ('chatgpt',))
    text = (tmp_path / 'chatgpt' / 'README.md').read_text(encoding='utf-8')
    assert 'Secure MCP Tunnel' in text
    assert '127.0.0.1' in text


def test_every_host_skill_set_is_rendered_from_the_operation_registry(tmp_path):
    """A new group must reach a host's skills without anyone copying its page by hand."""
    from capabilities_kernel import operations
    from surfaces import register_all

    register_all()
    groups = {operation.group for operation in operations.all_operations()}
    tool = _tool()
    tool.generate(tmp_path, ('codex', 'claude'))
    for host, relative in (('codex', '.agents/skills'), ('claude', 'skills')):
        written = {path.parent.name for path in (tmp_path / host / relative).glob('*/SKILL.md')}
        assert written == {'caixihui', *(f'cixi-{group}' for group in groups)}
        page = (tmp_path / host / relative / 'cixi-dataset' / 'SKILL.md').read_text(encoding='utf-8')
        assert page.startswith('---\nname: cixi-dataset') and '`dataset.preview`' in page
