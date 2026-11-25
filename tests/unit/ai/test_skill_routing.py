"""The automatic skill router: the host's cues actually decide, and `auto` reaches it.

`auto` is the panel's default. Before this measured slice the host handed the framework an empty
skill, so every automatic turn answered as `general`: the router existed but had nothing to read.
These cases pin the two halves — the host declares Chinese cues the router can score, and a turn
started with `auto` records which skill it chose.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
from agent_workspace import AgentWorkspace
from ai_host import CaiXiHuiHost

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[3]
EVAL = REPO / 'tools' / 'eval_skill_routing.py'


@pytest.fixture(scope='module')
def tasks():
    """The eval table, read from the tool that prints it — one table, two readers."""
    spec = importlib.util.spec_from_file_location('eval_skill_routing', EVAL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules['eval_skill_routing'] = module
    spec.loader.exec_module(module)
    return module.TASKS


@pytest.fixture(scope='module')
def workspace(tmp_path_factory):
    host = CaiXiHuiHost(data_dir=tmp_path_factory.mktemp('ai') / 'ai', lang='zh')
    instance = AgentWorkspace(host)
    yield instance
    instance.close()


class TestTheHostCues:
    def test_every_row_of_the_table_routes_to_an_acceptable_skill(self, workspace, tasks):
        misses = []
        for task in tasks:
            chosen = workspace.skills.route_many(task['prompt'], 'default')
            ids = [row['id'] for row in chosen]
            if not set(ids) & set(task['skills']):
                misses.append(f'{task["id"]}: chose {ids}, expected one of {task["skills"]}')
        assert misses == [], 'the automatic router lost: ' + '; '.join(misses)

    def test_an_empty_sentence_is_general_rather_than_a_guess(self, workspace):
        assert workspace.skills.route_many('', 'default') == []
        assert workspace.skills.route_many('   ', 'default') == []

    def test_every_host_skill_declares_a_cue_set(self, workspace):
        """A skill with no keyword can only be reached by its English id being typed."""
        from ai import skills as legacy_skills

        missing = [identifier for identifier, spec in legacy_skills.BUILTIN.items() if not spec.keywords]
        assert missing == [], f'skills auto-routing cannot read: {missing}'

    def test_new_capability_words_reach_the_expert_that_owns_them(self, workspace, tasks):
        """A capability can be fully generated and still unreachable if its Chinese cue is missing.

        The coverage matrix only proves structural reachability (an op appears in a catalog); the
        automatic turn chooses a skill by scoring words. These are the words a user actually types
        for the features added after the host declared its original cue sets.
        """
        cases = (
            ('帮我做卡方检验', 'analysis'),
            ('把两个类别列做交叉列联表', 'analysis'),
            ('把表按 6:4 分成两份写文件', 'analysis'),
            ('怎么批量下载导出文件？', 'project'),
        )
        for prompt, skill in cases:
            ids = [row['id'] for row in workspace.skills.route_many(prompt, 'default')]
            assert skill in ids, f'{prompt!r} chose {ids}, expected {skill}'
        # The table and the test must not drift into two different answers.
        assert {task['id'] for task in tasks} >= {
            'analysis-chisquare',
            'analysis-contingency',
            'split-table',
            'batch-download',
        }

    def test_a_cue_is_carried_across_the_host_boundary(self, workspace):
        """`ai.types.SkillSpec` is converted to the framework's own; the cues ride along."""
        found = {spec.id: spec for spec in workspace.host.skills()}
        assert found['charts'].keywords, 'the adapter dropped the host keywords'
