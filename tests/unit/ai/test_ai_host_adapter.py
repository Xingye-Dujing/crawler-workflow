"""The host adapter delegates the product's registries instead of copying them.

A tool keeps its legacy handler; only its declaration changes, and the engine adds no permission
gate of its own.
"""

from __future__ import annotations

import pytest
from agent_workspace import AgentWorkspace
from ai import skills as legacy_skills
from ai import tools as legacy_tools
from ai import validators as legacy_validators
from ai_host import CaiXiHuiHost
from ai_host.adapter import FRAMEWORK_TOOLS
from ai_host.manager import WorkspaceManager
from ai_host.providers import resolve_model, sync_workspace_catalog

pytestmark = pytest.mark.unit


@pytest.fixture
def host(tmp_path):
    return CaiXiHuiHost(data_dir=tmp_path / 'ai', lang='zh')


class TestTheToolCatalogue:
    def test_every_legacy_tool_is_ported_or_already_served_by_the_framework(self, host):
        tools = {spec.name: spec for spec in host.tools()}
        assert set(tools) | set(FRAMEWORK_TOOLS & set(legacy_tools.TOOLS)) >= set(legacy_tools.TOOLS)
        assert not set(tools) & set(FRAMEWORK_TOOLS)

    def test_the_handler_runs_the_legacy_function(self, host):
        tools = {spec.name: spec for spec in host.tools()}
        name = next(iter(tools))
        assert tools[name].handler.__wrapped__ is legacy_tools.TOOLS[name].handler


class TestTheSkillCatalogue:
    def test_every_builtin_skill_is_declared(self, host):
        skills = {spec.id: spec for spec in host.skills()}
        assert set(skills) == set(legacy_skills.BUILTIN)

    def test_a_skill_keeps_its_prompt_and_tools(self, host):
        skills = {spec.id: spec for spec in host.skills()}
        legacy = legacy_skills.BUILTIN['project']
        assert skills['project'].prompt == legacy.prompt
        assert skills['project'].tools == tuple(legacy.tools)

    def test_no_builtin_skill_is_greyed_for_an_undeclared_context_source(self, host, monkeypatch):
        monkeypatch.setattr('ai_host.adapter.get_setting', lambda key, default=None: True)
        workspace = AgentWorkspace(host)
        try:
            rows = workspace.skills.list('default', 'deepseek', 'deepseek-chat')
            unknown = [row['id'] for row in rows if str(row.get('why_not') or '').startswith('skill.contextUnknown:')]
            assert not unknown, f'the host forgot these context sources: {unknown}'
        finally:
            workspace.close()


class TestStoredModelsAreStillUsable:
    def test_a_stale_model_id_resolves_to_a_current_one(self):
        assert resolve_model('deepseek', 'deepseek-chat') == 'deepseek-flash'
        assert resolve_model('deepseek', 'deepseek-reasoner') == 'deepseek-flash'
        assert resolve_model('opencode_go', 'opencode-go') == 'deepseek-v4.1-flash'
        assert resolve_model('openrouter', 'openai/gpt-4o-mini') == 'openrouter/free'
        assert resolve_model('deepseek', 'deepseek-v4-pro') == 'deepseek-v4-pro'
        assert resolve_model('unknown', 'whatever') == 'whatever'


class TestTheWorkspaceCatalogue:
    def test_the_picker_shows_the_product_provider_facts(self, host):
        workspace = AgentWorkspace(host)
        try:
            sync_workspace_catalog(workspace)
            rows = {row['id']: row for row in workspace.providers('default')}
            deepseek = [model['id'] for model in rows['deepseek']['models']]
            go = [model['id'] for model in rows['opencode_go']['models']]
            free = [model['id'] for model in rows['openrouter']['models']]
            assert deepseek == ['deepseek-flash', 'deepseek-v4-pro']
            assert 'hy4-flash' in go
            assert 'qwen3.8-flash' not in go  # a Messages-only model cannot use this transport
            assert 'openrouter/free' in free
            assert 'openai/gpt-4o-mini' not in free
            assert rows['deepseek']['label_key'] == 'ai.provider.deepseek'
        finally:
            workspace.close()

    def test_the_manager_wires_the_catalog_for_every_account(self, tmp_path):
        manager = WorkspaceManager(tmp_path)
        try:
            rows = {row['id']: row for row in manager.workspace('default').providers('default')}
            assert [model['id'] for model in rows['deepseek']['models']] == ['deepseek-flash', 'deepseek-v4-pro']
        finally:
            manager.close()


class TestTheWorkspaceBoots:
    def test_the_product_settings_win_for_keys_it_already_owns(self, host, monkeypatch):
        def fake_setting(key, default=None):
            return {'ai_max_tool_result_chars': 4321}.get(key, default)

        monkeypatch.setattr('ai_host.adapter.get_setting', fake_setting)
        settings = host.settings()
        assert settings.get('tools.max_result_chars') == 4321
        assert settings.all()['tools.max_result_chars'] == 4321
        # A key the product has never heard of still comes from the workspace's own file.
        assert settings.get('chat.temperature') is not None

    def test_the_framework_sees_the_host_catalogue(self, host):
        workspace = AgentWorkspace(host)
        try:
            assert workspace.tools.get('project_facts') is not None
            assert workspace.skills.get('project', 'default') is not None
            assert workspace.commands.names() == ['compact', 'init', 'mode', 'skills', 'status']
            assert workspace.commands.host_names() == ['init']
        finally:
            workspace.close()

    def test_the_old_artifact_validators_gate_the_framework(self, host):
        workspace = AgentWorkspace(host)
        try:
            assert workspace.artifact_registry.kinds() == sorted(legacy_validators.registered_kinds())
            problems = workspace.artifact_registry.problems('workflow', {})
            assert problems and 'node list' in problems[0]
            assert workspace.artifact_registry.problems('note', {}) == []
        finally:
            workspace.close()


class TestTheReferenceSeam:
    def test_the_picker_offers_every_capability_skill(self, host):
        from capabilities_kernel import knowledge as kernel
        from capabilities_kernel import registry

        expected = {kernel.skill_id(manifest) for kind in kernel.KINDS for manifest in registry.manifests(kind)}
        rows = host.reference_candidates('default')
        skills = {row['id']: row for row in rows if row['kind'] == 'capability'}
        assert set(skills) == expected
        assert skills['node.tokenize']['detail'] == 'process'
        assert skills['node.tokenize']['label'] == 'tokenize'
        # An operator and a chart are capabilities too: the picker never truncates one kind away.
        assert 'operator.drop_null' in skills
        assert 'chart.bar' in skills

    def test_a_skill_reference_is_the_body_skill_load_returns(self, host):
        from ai import knowledge

        assert host.resolve_reference('capability', 'node.tokenize') == knowledge.load('node.tokenize')['markdown']

    def test_an_unknown_reference_kind_or_id_is_empty(self, host):
        assert host.resolve_reference('capability', 'node.nope') == ''
        assert host.resolve_reference('gadget', 'x') == ''
        assert host.resolve_reference('workflow', 'no-such-file') == ''

    def test_the_framework_merges_host_candidates_with_its_own(self, host):
        workspace = AgentWorkspace(host)
        try:
            workspace.add_file('default', 'note.txt')
            kinds = {row['kind'] for row in workspace.reference_candidates('default')}
        finally:
            workspace.close()
        assert {'capability', 'file'} <= kinds


class TestNoOfferBudget:
    def test_every_registered_tool_is_offered_regardless_of_the_allowlist(self, host):
        from agent_workspace.tools import ToolRegistry

        registry = ToolRegistry(store=None, host=host, settings=None, context=None, workspace_provider=None)
        for spec in host.tools():
            registry.register(spec)
        offered = {row['name'] for row in registry.schemas({'project_facts'}, limit=3)}
        assert 'workflow_current' in offered
        assert 'workflow_node' in offered
        assert 'workflow_run' in offered
