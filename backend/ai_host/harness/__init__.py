"""The replacement agent harness: provider models, tools, skills, graph and turn projection.

Import this package only where the new engine is selected. The running app still builds the old
workspace until the switch; importing the harness pulls ``deepagents`` and ``langchain``, and a build
that never uses them should not pay for that import.
"""

from ai_host.harness import skills
from ai_host.harness.control import control_tools
from ai_host.harness.graph import build as build_graph
from ai_host.harness.models import build as build_model
from ai_host.harness.projector import Projector
from ai_host.harness.runner import HarnessRunner
from ai_host.harness.service import HarnessService
from ai_host.harness.tools import bind_context, build_all, context, reset_context

__all__ = [
    'HarnessRunner',
    'HarnessService',
    'Projector',
    'bind_context',
    'build_all',
    'build_graph',
    'build_model',
    'context',
    'control_tools',
    'reset_context',
    'skills',
]
