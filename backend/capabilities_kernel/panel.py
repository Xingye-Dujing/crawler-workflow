"""The panel manifest: one declaration per UI surface, consumed by the hosts.

A panel is not a data-flow capability. It has no ports and no executor, and its facts are read by
a UI host rather than by the DAG, so it stays out of ``manifest.KINDS``: the generated node-shaped
catalogue has no section for a panel, and forcing one would make every node reader handle a kind it
never sees. This module is the whole contract — discovery, validation and the public projection.

The manifest imports only the standard library. Tools, skills, operations and i18n keys are
cross-checked by the host gate, never here, because their registries import the product's domain.
"""

from __future__ import annotations

import importlib
import re
from dataclasses import dataclass, field
from pathlib import Path

#: The panel wire version. A host that speaks another version refuses by name.
API_VERSION = 1

#: Which regions each host can draw. A panel says where it wants to live; the host says what it
#: can draw. A placement outside this table is a manifest defect, not a silently ignored panel.
HOST_REGIONS = {
    'island': ('main', 'side', 'settings', 'inline'),
    'classic': ('dock', 'floating', 'settings'),
}

#: The data-first renderer's views. A schema panel is read-only: a plugin's data half cannot
#: trigger a write, which is why ``actions`` is not a view (a write needs a client half and its
#: consent flow). An editor is a built-in renderer, so a third-party pack can never grow a code
#: path through a JSON field.
SCHEMA_VIEWS = ('list', 'detail', 'stats')

_ID = re.compile(r'^[a-z][a-z0-9_]{2,31}$')
_TOKEN = re.compile(r'^[a-z][a-z0-9._-]*$')

ROOT = Path(__file__).resolve().parent / 'panels'


@dataclass(frozen=True)
class Placement:
    """Where one host draws this panel, and which renderer it asks for."""

    host: str
    region: str
    order: int = 100
    renderer: str = 'schema'
    min_width: int = 0
    #: A required panel cannot be hidden; only the conversation and settings earn it.
    required: bool = False

    def problems(self, panel_id: str) -> list[str]:
        found = []
        if self.host not in HOST_REGIONS:
            found.append(f'{panel_id}: unknown host {self.host!r}')
        elif self.region not in HOST_REGIONS[self.host]:
            found.append(f'{panel_id}: host {self.host} cannot draw region {self.region!r}')
        if not isinstance(self.order, int) or not 0 <= self.order <= 1000:
            found.append(f'{panel_id}: placement order must be an integer between 0 and 1000')
        if not str(self.renderer or '').strip():
            found.append(f'{panel_id}: placement renderer is empty')
        if self.renderer == 'client' and self.host != 'island':
            found.append(f'{panel_id}: a client renderer is island-only; classic has no code host')
        if self.min_width and not 320 <= self.min_width <= 900:
            found.append(f'{panel_id}: min_width must be 0 or between 320 and 900')
        if self.required and panel_id not in ('chat', 'settings'):
            found.append(f'{panel_id}: only the conversation and settings may be required')
        return found

    def public(self) -> dict:
        return {
            'host': self.host,
            'region': self.region,
            'order': self.order,
            'renderer': self.renderer,
            'min_width': self.min_width,
            'required': self.required,
        }


@dataclass(frozen=True)
class PanelManifest:
    """One UI surface: who it is, where it draws, what it may do, what it contributes."""

    id: str
    title_key: str
    category: str
    placements: tuple[Placement, ...]
    api_version: int = API_VERSION
    version: int = 1
    #: A literal title for a panel that has no translation table (an installed pack). A built-in
    #: declares ``title_key`` instead; declaring both is a manifest defect.
    title: str = ''
    description_key: str = ''
    #: Host powers the panel needs (``user_files``, ``cmd_exec``, …). A host that lacks one hides
    #: the panel with a named reason instead of letting the click fail.
    capabilities: tuple[str, ...] = ()
    #: The operation permissions the panel's resources/actions require. The gate checks that this is
    #: exactly their union, so a panel cannot under-declare what it can reach.
    permissions: tuple[str, ...] = ()
    resources: tuple[str, ...] = ()
    actions: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    skills: tuple[str, ...] = ()
    context_key: str = ''
    #: A local-only panel is refused by name on a cloud host; the JS holds no second opinion.
    local_only: bool = False
    #: The data-first layout, used only by a ``schema`` renderer.
    schema: dict = field(default_factory=dict)

    def problems(self) -> list[str]:
        """Every structural defect, named by field. Empty means the declaration is usable."""
        found = []
        if not _ID.match(str(self.id or '')):
            found.append(f'{self.id or "(empty)"}: id must be lower snake_case (3–32 characters)')
        if not str(self.title_key or '').strip() and not str(self.title or '').strip():
            found.append(f'{self.id}: a title_key or a literal title is required')
        if str(self.title_key or '').strip() and str(self.title or '').strip():
            found.append(f'{self.id}: declare a title_key or a title, not both')
        if not str(self.category or '').strip():
            found.append(f'{self.id}: category is empty')
        if self.api_version != API_VERSION:
            found.append(f'{self.id}: api_version {self.api_version} is not {API_VERSION}')
        if not isinstance(self.version, int) or self.version < 1:
            found.append(f'{self.id}: version must be a positive integer')
        if not self.placements:
            found.append(f'{self.id}: declares no placement')
        seen_hosts = set()
        schema = self.schema if isinstance(self.schema, dict) else {}
        for placement in self.placements:
            found.extend(placement.problems(self.id))
            if placement.host in seen_hosts:
                found.append(f'{self.id}: host {placement.host} is placed twice')
            seen_hosts.add(placement.host)
            if placement.renderer == 'schema' and not schema:
                found.append(f'{self.id}: a schema renderer needs a schema view')
            if schema and placement.renderer == 'schema':
                view = str(schema.get('view') or '')
                if view not in SCHEMA_VIEWS:
                    found.append(f'{self.id}: schema.view {view or "(empty)"} is not one of {SCHEMA_VIEWS}')
        if not isinstance(self.schema, dict):
            found.append(f'{self.id}: schema must be an object')
        schema_placements = [item for item in self.placements if item.renderer == 'schema']
        if schema_placements:
            operation = str(schema.get('operation') or '')
            if operation and operation not in self.resources:
                found.append(f'{self.id}: schema.operation {operation!r} is not one of its resources')
            if len(schema_placements) == len(self.placements) and self.actions:
                found.append(f'{self.id}: a schema panel only reads; declare actions on a client half')
        columns = schema.get('columns')
        if columns is not None and (
            not isinstance(columns, list) or any(not isinstance(name, str) or not name.strip() for name in columns)
        ):
            # The renderer maps over this list; a string would draw its characters, a number would
            # throw inside React. A JSON declaration is not allowed to crash a host.
            found.append(f'{self.id}: schema.columns must be a list of column names')
        for name in self.capabilities:
            if not _TOKEN.match(str(name or '')):
                found.append(f'{self.id}: capability {name!r} is not a token')
        for name in self.permissions:
            if not str(name or '').startswith(('read:', 'write:')) and name not in (
                'net:http',
                'provider:custom',
                'code:execute',
                'spawn:process',
            ):
                found.append(f'{self.id}: permission {name!r} is not a permission token')
        found.extend(self._declaration_problems())
        for attr in ('tools', 'skills'):
            values = getattr(self, attr)
            if len(set(values)) != len(values):
                found.append(f'{self.id}: {attr} declares a duplicate')
            for value in values:
                if not _TOKEN.match(str(value or '')):
                    found.append(f'{self.id}: {attr} entry {value!r} is not a token')
        if self.context_key and not str(self.context_key).startswith('panel.'):
            found.append(f'{self.id}: context_key must name a panel.* i18n key')
        if not isinstance(self.local_only, bool):
            found.append(f'{self.id}: local_only must be a bool')
        return found

    def _declaration_problems(self) -> list[str]:
        """Structural only: a manifest is loaded before the product registers its operations.

        Whether a named operation/tool/skill/preview exists is a cross-registry fact, checked by the
        host gate (``tests/unit/panels/test_cross_registry.py``) and refused at call time
        (``panel_host.dispatch``) rather than by making the kernel import the product.
        """
        found = []
        overlap = set(self.resources) & set(self.actions)
        if overlap:
            found.append(f'{self.id}: {", ".join(sorted(overlap))} is both a resource and an action')
        for operation_id in (*self.resources, *self.actions):
            if not _TOKEN.match(str(operation_id or '')):
                found.append(f'{self.id}: operation {operation_id!r} is not a group.verb id')
        return found

    def placement(self, host: str) -> Placement | None:
        return next((item for item in self.placements if item.host == host), None)

    def public(self) -> dict:
        """The catalogue row the host reads (health is added by the host, not the declaration)."""
        return {
            'id': self.id,
            'title_key': self.title_key,
            'title': self.title,
            'description_key': self.description_key,
            'category': self.category,
            'version': self.version,
            'capabilities': list(self.capabilities),
            'permissions': list(self.permissions),
            'resources': list(self.resources),
            'actions': list(self.actions),
            'tools': list(self.tools),
            'skills': list(self.skills),
            'context_key': self.context_key,
            'local_only': bool(self.local_only),
            'placements': [item.public() for item in self.placements],
            'schema': dict(self.schema),
        }


_CACHE: dict[str, PanelManifest] = {}
_ALL: tuple[PanelManifest, ...] | None = None


class PanelError(ValueError):
    """A panel tree that cannot answer honestly: duplicate id, wrong version, missing operation."""


def describe() -> dict[str, tuple[str, str]]:
    """``{id: (declaring path, module)}`` — the directory name *is* the id, so a mismatch is caught."""
    if not ROOT.is_dir():
        raise PanelError(f'the panel tree {ROOT} is not readable; ship it as data in a compiled bundle')
    found: dict[str, tuple[str, str]] = {}
    for entry in sorted(ROOT.iterdir()):
        if entry.name.startswith(('_', '.')) or entry.name == '__pycache__':
            continue
        if entry.is_file() and entry.suffix == '.py':
            ident, module = entry.stem, f'capabilities_kernel.panels.{entry.stem}'
        elif entry.is_dir() and (entry / 'manifest.py').is_file():
            ident, module = entry.name, f'capabilities_kernel.panels.{entry.name}.manifest'
        else:
            continue
        if ident in found:
            raise PanelError(f'panel {ident} is declared twice: {found[ident][0]} and {entry}')
        found[ident] = (str(entry), module)
    return found


def _load(ident: str, module: str) -> PanelManifest:
    imported = importlib.import_module(module)
    manifest = getattr(imported, 'MANIFEST', None)
    if not isinstance(manifest, PanelManifest):
        raise PanelError(f'{module} does not declare a PanelManifest as MANIFEST')
    if manifest.id != ident:
        raise PanelError(f'{module} declares id {manifest.id!r}; its directory is {ident!r}')
    problems = manifest.problems()
    if problems:
        raise PanelError(f'panel {ident} is incomplete: ' + '; '.join(problems))
    return manifest


def manifests() -> tuple[PanelManifest, ...]:
    """Every built-in panel, ordered by id (placement order belongs to the host view)."""
    global _ALL
    if _ALL is None:
        loaded = []
        for ident, (_path, module) in describe().items():
            manifest = _CACHE.get(module) or _load(ident, module)
            _CACHE[module] = manifest
            loaded.append(manifest)
        _ALL = tuple(sorted(loaded, key=lambda item: item.id))
    return _ALL


def get(ident: str) -> PanelManifest | None:
    entry = describe().get(str(ident or ''))
    if entry is None:
        return None
    return _CACHE.get(entry[1]) or _load(str(ident), entry[1])


def reset_for_tests() -> None:
    """Drop both caches; the next read re-discovers the tree. Manifest modules stay imported."""
    global _ALL
    _CACHE.clear()
    _ALL = None
