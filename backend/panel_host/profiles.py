"""Built-in panel compositions.

A profile is a named set and order, not a second copy of the panel facts: it names ids the registry
already knows. An id no declaration matches simply never matches an entry, so a typo would narrow
the rail silently; a test pins every profile id to a declared panel instead of letting the map
guess. Profiles apply to the React island; the classic page's dock is a workflow tool set and stays
complete (the account ``hidden`` list still hides one there).
"""

from __future__ import annotations

DEFAULT = 'workspace'

LABELS = {
    'workspace': 'panel.profile.workspace',
    'research': 'panel.profile.research',
    'focus': 'panel.profile.focus',
    'minimal': 'panel.profile.minimal',
}

PROFILES = {
    'workspace': (
        'chat',
        'sessions',
        'monitors',
        'skills',
        'plugins',
        'python',
        'knowledge',
        'artifacts',
        'viewer',
        'todos',
        'git',
        'workspace',
        'settings',
    ),
    'research': ('chat', 'sessions', 'artifacts', 'viewer', 'todos', 'knowledge', 'workspace', 'settings'),
    'focus': ('chat', 'sessions', 'settings'),
    'minimal': ('chat', 'settings'),
}


def get(name: str) -> tuple[str, ...]:
    return PROFILES.get(str(name or ''), PROFILES[DEFAULT])


def public() -> list[dict]:
    return [{'id': key, 'label_key': LABELS[key], 'panels': list(value)} for key, value in PROFILES.items()]
