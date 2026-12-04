"""A skill must not teach a tool this build cannot run.

``SkillSpec.tools`` is rendered into ``SKILL.md`` as ``include_tools`` and read by the model as "the
verbs this skill brings". A name with no handler is worse than a missing line: the model plans around
a call that will fail, and nothing in the suite noticed when the engine swap left several behind.

The remaining debt is the host toolset the harness has not ported (python_*, run_cmd,
workspace_import). It is listed here with a reason and a plan item, and an entry that stops being
needed fails the gate — exemptions are debt, not furniture. Deleting a skill's use of a tool is
always allowed.
"""

from __future__ import annotations

import pytest
from ai import skills
from ai.tools import TOOLS
from ai.tools.policy import CONTROL_TOOLS

pytestmark = pytest.mark.unit

#: ``{skill_id: {tool_name: reason}}`` — one entry per tool the harness does not offer yet.
DEBT: dict[str, dict[str, str]] = {
    'python': {
        'python_scripts': 'P12.6: the python_* host tools are not ported into the harness',
        'python_script': 'P12.6: the python_* host tools are not ported into the harness',
        'python_save_script': 'P12.6: the python_* host tools are not ported into the harness',
        'python_run': 'P12.6: the python_* host tools are not ported into the harness',
        'python_files': 'P12.6: the python_* host tools are not ported into the harness',
        'python_read': 'P12.6: the python_* host tools are not ported into the harness',
        'python_write': 'P12.6: the python_* host tools are not ported into the harness',
    },
    'conductor': {
        'python_scripts': 'P12.6: the python_* host tools are not ported into the harness',
        'python_run': 'P12.6: the python_* host tools are not ported into the harness',
    },
    'catbus': {
        'run_cmd': 'P12.6: the harness offers no command tool (no shell surface by design)',
        'workspace_import': 'P12.6: workspace_import is a host tool the harness has not ported',
    },
}


def _skills() -> dict:
    declared = skills.all_skills()
    return declared if isinstance(declared, dict) else dict(declared)


def _missing(spec) -> set[str]:
    known = set(TOOLS) | set(CONTROL_TOOLS)
    return {str(name) for name in (spec.tools or ()) if str(name) not in known}


def test_every_unoffered_tool_is_declared_debt():
    undeclared = []
    for skill_id, spec in _skills().items():
        allowed = DEBT.get(skill_id, {})
        for name in sorted(_missing(spec) - set(allowed)):
            undeclared.append(f'{skill_id}: {name}')
    assert not undeclared, 'a skill teaches a tool this build does not offer: ' + '; '.join(undeclared)


def test_debt_is_real_and_has_a_reason():
    """An exemption that is no longer needed, or that explains nothing, is a stale exemption."""
    stale = []
    for skill_id, entries in DEBT.items():
        spec = _skills().get(skill_id)
        if spec is None:
            stale.append(f'{skill_id}: no such skill')
            continue
        missing = _missing(spec)
        for name, reason in entries.items():
            if name not in missing:
                stale.append(f'{skill_id}: {name} is offered now (or no longer listed)')
            elif len(str(reason).strip()) < 10:
                stale.append(f'{skill_id}: {name} has no reason')
    assert not stale, '; '.join(stale)


def test_the_gate_sees_a_missing_tool():
    """The rule is tested against the shape it bans, or it could pass by finding nothing."""
    from types import SimpleNamespace

    spec = SimpleNamespace(tools=('definitely_not_a_tool',))
    assert _missing(spec) == {'definitely_not_a_tool'}
