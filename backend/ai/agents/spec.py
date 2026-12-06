"""One external agent runtime, declared as data.

A runtime is not a provider. A provider answers a chat request with text and tool calls that THIS
product executes; a runtime owns its own prompt, its own tools and its own loop, and it speaks a
process protocol (ACP) instead of an HTTP chat API. What the product keeps is the contract around
it: the turn's scope, the streamed events, the usage and the refusals by name.

The declaration is one file per runtime (``opencode.py``, ``codebuddy.py``) plus a line in
``registry.py`` — the same seam the platform crawlers and the providers use. Site facts stay in the
entry; the shared layer never branches on who is answering.
"""

from __future__ import annotations

from dataclasses import dataclass, field

#: What the owner lets the external agent do in one turn. Chosen before the turn starts, because a
#: permission pause cannot be resumed by this engine: the stream belongs to the child process, and a
#: restart has no pending request to answer.
SCOPES = ('read', 'project', 'full')


@dataclass(frozen=True)
class RuntimeSpec:
    """One external agent CLI and the facts that differ between them."""

    id: str
    label_key: str
    notes_key: str
    #: Program name on PATH. A user moves it with ``env_bin`` (a full path) when it lives elsewhere.
    command: str
    #: Arguments that put the CLI into ACP mode.
    args: tuple = ()
    #: The environment variable that overrides ``command`` with an absolute path.
    env_bin: str = ''
    #: Extra CLI arguments that set this runtime's own permission mode per scope, when it has one.
    scope_args: dict = field(default_factory=dict)
    #: Extra environment for the child, by scope (never a credential: the CLI keeps its own login).
    scope_env: dict = field(default_factory=dict)
    #: A runtime that runs a program on this machine. Cloud mode refuses it by name.
    local_only: bool = True

    def argv(self, scope: str) -> list:
        return [self.command, *self.args, *self.scope_args.get(str(scope or 'read'), ())]

    def env(self, scope: str) -> dict:
        return dict(self.scope_env.get(str(scope or 'read'), {}))

    def public(self) -> dict:
        return {
            'id': self.id,
            'label_key': self.label_key,
            'notes_key': self.notes_key,
            'local_only': self.local_only,
            'scopes': list(SCOPES),
        }
