"""OpenCode as an external agent runtime (``opencode acp``).

OpenCode starts a private server for its own use, so one process serves the session and no port is
opened. Its ACP mode accepts MCP servers on ``session/new``, reports usage and cost, and lets the
client answer permission requests — the three things this product needs.
"""

from ai.agents.spec import RuntimeSpec

SPEC = RuntimeSpec(
    id='opencode',
    label_key='ai.runtime.opencode',
    notes_key='ai.runtimeNote.opencode',
    command='opencode',
    args=('acp',),
    env_bin='CIXI_OPENCODE_BIN',
    #: No scope flags: OpenCode asks per action, and the turn answers by scope. A flag here would
    #: be a second opinion about the same decision.
    scope_args={},
)
