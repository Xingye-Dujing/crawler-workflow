"""CodeBuddy / WorkBuddy Code CLI as an external agent runtime (``codebuddy --acp``).

The CLI belongs to a desktop product the user logs into; its quota is theirs. The process-level
permission mode is the runtime's own answer for the same scope the turn enforces, so a tool that
fires before our answer arrives still cannot exceed what the owner picked. It is a second guard,
not a replacement: the turn answers every permission request by the scope too.
"""

from ai.agents.spec import RuntimeSpec

SPEC = RuntimeSpec(
    id='codebuddy',
    label_key='ai.runtime.codebuddy',
    notes_key='ai.runtimeNote.codebuddy',
    command='codebuddy',
    args=('--acp',),
    env_bin='CIXI_CODEBUDDY_BIN',
    scope_args={
        'read': ('--permission-mode', 'plan'),
        'project': ('--permission-mode', 'acceptEdits'),
        'full': ('--permission-mode', 'bypassPermissions'),
    },
)
