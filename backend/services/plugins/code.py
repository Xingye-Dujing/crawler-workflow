"""Local code plugins: the one kind that executes third-party Python, and its bounds.

A ``code`` manifest points at a ``.py`` file inside the account's own ``plugins/`` directory. The
file exposes ``register(registry)`` and contributes tools, providers and skills through the
registrar below. Nothing is registered into a process-wide table: a contribution is loaded for the
account whose ledger names it, merged into that account's overlay, and disappears with the plugin.

This is not a sandbox. The file runs in this process with this user's rights, which is why the
install door is local/admin only and cloud mode refuses the kind by name. The two path rules (a
relative ``.py`` entry, resolved inside the plugin root) stop a manifest from naming a file the
user did not place there; they do not make the code safe.

Loading happens once per (path, mtime, size): editing the file is picked up on the next turn, and a
plugin that breaks after it was installed is skipped with one named console line instead of taking
the turn down.
"""

from __future__ import annotations

import importlib.util
import itertools
import logging
import sys
from pathlib import Path, PurePosixPath

from ai.types import SkillSpec, ToolSpec

from i18n import t

logger = logging.getLogger(__name__)


def root_for(account: str) -> Path:
    """The account's own plugin directory (the tree the installer and the ledger agree on)."""
    from runtime import paths

    return Path(paths.for_account(account).ai_plugins_dir)


def resolve(root: Path, entry: str, suffix: str = '.py') -> Path:
    """The entry file under *root*, or a refusal naming which rule it broke.

    ``suffix`` is the file type the caller means (a Python plugin entry, a panel's browser half);
    the path rules are the same for both.
    """
    relative = PurePosixPath(str(entry or ''))
    if relative.is_absolute() or not relative.parts:
        raise ValueError('an entry must be a relative path')
    if '..' in relative.parts:
        raise ValueError('an entry may not climb out of the plugin directory')
    if relative.suffix != suffix:
        raise ValueError(f'a plugin entry must be a {suffix} file')
    base = Path(root).resolve()
    target = (base / relative).resolve()
    if base not in target.parents:
        raise ValueError('the entry resolves outside the plugin directory')
    if not target.is_file():
        raise ValueError(f'no such plugin file: {relative.as_posix()}')
    return target


class Registrar:
    """What a plugin may add. A duplicate name inside one plugin is refused, not overwritten."""

    def __init__(self) -> None:
        self.tools: dict[str, ToolSpec] = {}
        self.providers: dict = {}
        self.skills: dict[str, SkillSpec] = {}

    def add_tool(
        self,
        name: str,
        description: str,
        parameters: dict,
        handler,
        permission: str = 'read:project',
    ) -> None:
        key = str(name or '').strip()
        if not key or key in self.tools:
            raise ValueError(f'tool {key or "(empty)"} is declared twice')
        if not callable(handler):
            raise ValueError(f'tool {key} has no handler')
        self.tools[key] = ToolSpec(
            name=key,
            description=str(description or ''),
            parameters=parameters or {'type': 'object', 'properties': {}},
            permission=str(permission or 'read:project'),
            handler=handler,
            builtin=False,
        )

    def add_provider(self, provider) -> None:
        identifier = str(getattr(getattr(provider, 'spec', None), 'id', '') or '')
        if not identifier or identifier in self.providers:
            raise ValueError(f'provider {identifier or "(empty)"} is declared twice')
        self.providers[identifier] = provider

    def add_skill(self, **fields) -> None:
        identifier = str(fields.get('id') or '').strip()
        if not identifier or identifier in self.skills:
            raise ValueError(f'skill {identifier or "(empty)"} is declared twice')
        payload = dict(fields)
        payload.setdefault('name_key', identifier)
        payload.setdefault('description_key', identifier)
        payload['builtin'] = False
        payload['context'] = tuple(payload.get('context') or ('project',))
        payload['tools'] = tuple(payload.get('tools') or ())
        self.skills[identifier] = SkillSpec(**payload)


_CACHE: dict[str, tuple[tuple, Registrar]] = {}
_LOADS = itertools.count(1)


def load(path: Path, plugin_id: str) -> Registrar:
    """Import one plugin file and call ``register``; cached until the file's bytes change."""
    stat = path.stat()
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _CACHE.get(str(path))
    if cached is not None and cached[0] == key:
        return cached[1]
    module_name = f'cixi_plugin_{plugin_id.replace(".", "_").replace("-", "_")}_{next(_LOADS)}'
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    if spec is None or spec.loader is None:
        raise ValueError(f'cannot import {path.name}')
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
        register = getattr(module, 'register', None)
        if not callable(register):
            raise ValueError('a code plugin must expose register(registry)')
        registrar = Registrar()
        module.register(registrar)
    except Exception as exc:
        sys.modules.pop(module_name, None)
        raise ValueError(f'{type(exc).__name__}: {exc}') from exc
    _CACHE[str(path)] = (key, registrar)
    return registrar


_BROKEN: set[tuple] = set()


def contributions(root: Path, plugin_id: str, manifest: dict) -> Registrar:
    """One enabled ledger row's contributions; a broken plugin is skipped with ONE console line."""
    try:
        path = resolve(root, str(manifest.get('entry') or ''))
    except Exception as exc:
        marker = (str(root), plugin_id, str(manifest.get('entry') or ''))
        if marker not in _BROKEN:
            _BROKEN.add(marker)
            logger.warning(t('plugin.skipped', plugin=plugin_id or '?', detail=f'{type(exc).__name__}: {exc}'))
        return Registrar()
    stat = path.stat()
    marker = (str(path), stat.st_mtime_ns, stat.st_size)
    if marker in _BROKEN:
        return Registrar()
    try:
        return load(path, plugin_id)
    except Exception as exc:
        _BROKEN.add(marker)
        logger.warning(t('plugin.skipped', plugin=plugin_id or '?', detail=f'{type(exc).__name__}: {exc}'))
        return Registrar()
