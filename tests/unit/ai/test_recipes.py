"""The product's recipes are data: every step names a real tool and only requires an earlier step."""

from __future__ import annotations

import pytest
from ai import recipes, tools
from ai.tools.policy import HOST_GENERIC_TOOLS

pytestmark = pytest.mark.unit


def test_every_step_names_a_registered_tool():
    known = set(tools.TOOLS) | set(HOST_GENERIC_TOOLS)
    for recipe in recipes.RECIPES:
        assert recipe['steps']
        for step in recipe['steps']:
            assert step['tool'] in known, (recipe['id'], step['tool'])


def test_a_requires_names_an_earlier_step():
    for recipe in recipes.RECIPES:
        seen = set()
        for step in recipe['steps']:
            for required in step.get('requires') or ():
                assert required in seen, (recipe['id'], step['id'], required)
            seen.add(step['id'])
