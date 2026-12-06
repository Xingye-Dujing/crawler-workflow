"""External agent runtimes: a whole turn can run on a CLI the owner already pays for.

A runtime is a program with its own model, its own tool loop and its own login (CodeBuddy's quota,
an OpenCode plan). The product keeps the surface: the same event stream, the same transcript, the
same artifacts, and a permission scope the owner chooses before the turn starts. The turn is still
one LangGraph turn, so stop, retry, branch and the durable log all behave as usual.

Nothing here imports the agent engine; ``ai_host/harness`` is the only side that does.
"""

from ai.agents import prompt
from ai.agents.registry import ORDER, RUNTIMES, catalog, get, probe
from ai.agents.spec import SCOPES, RuntimeSpec
from ai.agents.turn import models, run

__all__ = ['ORDER', 'RUNTIMES', 'SCOPES', 'RuntimeSpec', 'catalog', 'get', 'models', 'probe', 'prompt', 'run']
