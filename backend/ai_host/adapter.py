"""采析绘 as the harness host: the ONE place domain knowledge enters the engine.

Nothing here re-implements the engine. Facts come from the product's generated project map, tools
and skills are the existing registries converted to the framework's declarations. A tool keeps its
handler signature ``(args, ctx)``, so migration is a declaration change, not a rewrite.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from ai import environment as product_environment
from ai import files as product_files
from ai import validators as legacy_validators
from ai.context import project_facts
from core.config import Config
from runtime import account_context


@dataclass(frozen=True)
class ArtifactGroup:
    id: str
    label: str = ''
    root: str = ''
    kind: str = ''
    metadata: dict = field(default_factory=dict)
    created_at: str = ''


@dataclass(frozen=True)
class HostEnvironment:
    kind: str
    source_root: str = ''
    extra: dict = field(default_factory=dict)

    @property
    def local(self) -> bool:
        return self.kind in ('local', 'desktop')

    @property
    def cloud(self) -> bool:
        return self.kind == 'cloud'

    def capabilities(self) -> dict:
        return {'kind': self.kind, 'label_key': f'host.{self.kind}', **self.extra}


class CaiXiHuiHost:
    """The product's HostAdapter. Domain facts/tools/skills live here, never in the framework."""

    def __init__(self, *, data_dir=None, lang: str = 'zh', **_kwargs):
        self._data_dir = Path(data_dir or '.')
        self.lang = str(lang or 'zh')

    def data_dir(self) -> Path:
        return Path(self._data_dir)

    def artifact_group(self, _account: str, group_id: str):
        return next((group for group in self.artifact_groups() if group.id == group_id), None)

    def facts(self) -> dict:
        return {'project': project_facts()}

    def artifact_validators(self) -> dict:
        """The product's strict artifact validators, by kind.

        The framework runs these before storing a proposal and again before applying it, so a
        malformed workflow/memory draft is refused by name. They validate only; a validator that
        normalizes its payload (the old agent's ``Validation.payload``) still does so on the product
        side when applied.
        """
        return {kind: self._validator(kind) for kind in sorted(legacy_validators.registered_kinds())}

    @staticmethod
    def _validator(kind: str):
        def validate(payload: dict) -> list[str]:
            result = legacy_validators.check(kind, payload or {})
            if result is None or result.ok:
                return []
            return list(result.problems or [result.message])

        return validate

    # ── the machine this host runs on ────────────────────────────────────────

    def environment(self):
        kind = 'cloud' if Config.CLOUD_MODE else ('desktop' if product_environment.kind() == 'desktop' else 'local')
        return HostEnvironment(
            kind=kind,
            source_root=product_environment.code_root(),
            extra=product_environment.capabilities(),
        )

    def bind_account(self, account: str, lang: str = '') -> None:
        """A turn runs on its own thread: bind the account tree and the language there.

        ``paths.active()`` reads this context; without it a tool that writes (a dataset grant, a
        script, a monitor delivery) would write the local owner's tree for a signed-in account.
        """
        from i18n import set_lang

        account_context.bind(self._account_record(account))
        if lang:
            set_lang(lang)

    @staticmethod
    def _account_record(account: str):
        """The identity behind a user id: the registered row when accounts exist, else the owner."""
        if not account or account == 'default':
            return None
        from runtime.account_context import Account

        from services.accounts.service import get_account_service

        row = get_account_service().store.get_user(str(account))
        if not row:
            return None
        return Account(
            user_id=str(row['user_id']),
            username=str(row['username']),
            role=str(row['role']),
            must_change_password=bool(row['must_change_password']),
        )

    # ── the product's own services the engine delegates to ───────────────────

    def search(self, query: str, limit: int = 3, api_key: str = '') -> list[dict]:
        return list(product_files.search(api_key, str(query or ''), count=max(1, int(limit or 3))).get('results') or [])

    def fetch(self, url: str, api_key: str = '') -> str:
        page = product_files.fetch(api_key, str(url or ''))
        title = str(page.get('title') or '')
        content = str(page.get('content') or '')
        return f'{title}\n\n{content}'.strip() if title else content

    def command_allowlist(self) -> tuple[str, ...]:
        from ai.workspace import ALLOWED_COMMANDS

        return tuple(sorted(ALLOWED_COMMANDS))

    def import_table(self, path: str) -> dict:
        from ai import workspace as product_workspace

        return product_workspace.import_path(str(path or ''))

    # ── artifact groups and skill resources ───────────────────────────────────

    def artifact_groups(self) -> list[ArtifactGroup]:
        """One run → one export folder; the ledger owns the grouping."""
        from runtime import paths, stores

        from services.exports.groups import LEGACY_GROUP, build_tree

        export_dir = paths.active().export_dir
        ledger = stores.get_run_store().run_ledger()
        groups = []
        for row in build_tree(export_dir, ledger, limit=500):
            groups.append(
                ArtifactGroup(
                    id=str(row['id']),
                    label=str(row['label']),
                    root=os.path.join(export_dir, row['id']) if row['id'] != LEGACY_GROUP else export_dir,
                    kind='run',
                    metadata={
                        'run_id': str(row.get('run_id') or ''),
                        'workflow_name': str(row.get('workflow_name') or ''),
                        'status': '',
                    },
                    created_at=str(row.get('created_at') or ''),
                )
            )
        return groups

    def artifact_group_entries(self, _account: str, group_id: str) -> list[dict]:
        from runtime import paths

        from services.exports.groups import list_group

        return list_group(paths.active().export_dir, group_id, limit=500)

    def artifact_roots(self, _account: str) -> list[str]:
        """The export folder is the only directory a mounted group may point into."""
        from runtime import paths

        return [paths.active().export_dir]

    def artifact_group_guidance(self, group) -> str:
        meta = getattr(group, 'metadata', {}) or {}
        workflow = str(meta.get('workflow_name') or '')
        return (
            f"This folder is one workflow run's export group ({workflow or group.label}). "
            'List names first, then read only the files a question needs. CSV/JSON files are run '
            'outputs; reports/charts are read-only artefacts. Do not read the whole folder into context.'
        )

    def skill_resources(self, skill_id: str) -> list[dict]:
        if skill_id == 'catbus':
            return [
                {'name': 'SKILL.md', 'description': 'CatBus rules and commands'},
                {'name': 'reference/commands.md', 'description': 'Command reference'},
                {'name': 'workflows/collect.md', 'description': 'Collection workflow'},
            ]
        if skill_id == 'python':
            return [{'name': 'python_scripts', 'description': 'The saved script library'}]
        if skill_id == 'developer':
            return [{'name': 'source', 'description': 'The read-only source snapshot'}]
        return []

    def skill_resource(self, skill_id: str, name: str) -> str:
        if skill_id == 'catbus':
            from runtime import paths

            safe = str(name or '').replace('\\', '/').strip('/')
            root = Path(product_environment.code_root() or Path(paths.active().ai_db).parent)
            path = (root / 'docs' / 'catbus' / safe).resolve()
            if not str(path).startswith(str((root / 'docs' / 'catbus').resolve())):
                return ''
            try:
                return path.read_text(encoding='utf-8', errors='replace')[:12000]
            except OSError:
                return ''
        return ''

    # ── @ references ─────────────────────────────────────────────────────────

    def reference_candidates(self, _account: str, _query: str = '') -> list[dict]:
        """The product's own picker rows: skills, saved workflows, exports, datasets and runs.

        The framework merges these with its store-owned files/artifacts/conversations and applies
        the query, so this method only describes product objects; it never filters or pages.
        """
        from ai import capability_docs
        from runtime import stores

        rows: list[dict] = []
        for skill in capability_docs.catalog(limit=capability_docs.MAX_LIMIT)['skills']:
            rows.append({'kind': 'capability', 'id': skill['id'], 'label': skill['title'], 'detail': skill['category']})
        for dataset in stores.get_dataset_store().list_datasets(limit=60):
            rows.append(
                {
                    'kind': 'dataset',
                    'id': str(dataset.get('dataset_id') or ''),
                    'label': str(dataset.get('name') or dataset.get('dataset_id') or ''),
                    'detail': f'{int(dataset.get("row_count") or 0)} 行',
                }
            )
        for saved in stores.get_workflow_manager().describe()[:40]:
            rows.append(
                {
                    'kind': 'workflow',
                    'id': str(saved.get('name') or ''),
                    'label': str(saved.get('name') or ''),
                    'detail': f'{int(saved.get("nodes") or 0)} 节点',
                }
            )
        for run in stores.get_run_store().run_ledger()[:40]:
            rows.append(
                {
                    'kind': 'run',
                    'id': str(run.get('run_id') or ''),
                    'label': str(run.get('workflow_name') or run.get('run_id') or ''),
                    'detail': f'{run.get("status") or ""} · {len(run.get("files") or [])} 个产物',
                }
            )
        from runtime import paths

        from services.exports.browser import list_exports

        for export in list_exports(paths.active().export_dir, limit=40):
            rows.append(
                {
                    'kind': 'export',
                    'id': str(export.get('name') or ''),
                    'label': str(export.get('name') or ''),
                    'detail': f'{int(export.get("size") or 0) // 1024} KB',
                }
            )
        for group in self.artifact_groups():
            rows.append(
                {
                    'kind': 'group',
                    'id': group.id,
                    'label': group.label,
                    'detail': f'{len(self.artifact_group_entries("", group.id))} 个文件',
                }
            )
        from services import knowledge as knowledge_store

        try:
            notes = knowledge_store.listing(limit=40)
        except ValueError:  # an unreadable knowledge DB must not take the picker down
            notes = []
        for note in notes:
            rows.append(
                {
                    'kind': 'knowledge',
                    'id': str(note.get('id') or ''),
                    'label': str(note.get('title') or note.get('id') or ''),
                    'detail': str(note.get('tags') or note.get('project') or ''),
                }
            )
        return rows

    def resolve_dataset(self, dataset_id: str):
        from ai import reference_text

        return reference_text.dataset(str(dataset_id or ''))

    def resolve_run(self, run_id: str):
        from ai import reference_text

        return reference_text.run(str(run_id or ''))

    def resolve_reference(self, kind: str, identifier: str) -> str:
        from ai import reference_text

        # The picker offers datasets and runs; the adapters below keep every reader in this one
        # place, and a kind the host can name must also be a kind it can read.
        if kind == 'dataset':
            return str(self.resolve_dataset(identifier) or '')
        if kind == 'run':
            return str(self.resolve_run(identifier) or '')
        if kind == 'group':
            group = self.artifact_group('default', str(identifier or ''))
            if group is None:
                return ''
            names = [row['name'] for row in self.artifact_group_entries('default', group.id)]
            return (f'产物分组 {group.label}\n' + '\n'.join(f'- {name}' for name in names))[:1200]
        reader = {
            'workflow': reference_text.workflow,
            'export': reference_text.export,
            'capability': reference_text.skill,
            'knowledge': reference_text.knowledge,
        }.get(str(kind or ''))
        return str(reader(str(identifier or '')) if reader else '')

    def recipes(self) -> list[dict]:
        """The product's ordered plans; the framework owns the run, evidence and tool mask."""
        from ai import recipes as product_recipes

        return [dict(recipe) for recipe in product_recipes.RECIPES]

    def apply_artifact(self, kind: str, payload: dict) -> dict:
        """The product applies each artifact through its own typed endpoint (workflow/memory/chart).

        The framework's generic apply door stays closed here rather than guessing a writer: a kind
        with no typed endpoint is refused by name, and the card's button is what actually applies.
        """
        raise NotImplementedError(f'artifacts of kind {kind} are applied through their own endpoint')


def _gated(spec):
    """The one door a host tool enters; the product imposes no extra permission gate.

    It used to refuse code/Python/files by cloud shape, a setting or machine role. Those refusals
    removed capabilities the host actually exposes (a local desktop build has all three), and a
    model that could not even attempt the call could not report why. The handler still refuses a
    genuinely impossible operation by name; the wiring here is a plain pass-through.
    """

    def run(args, ctx):
        runtime_ctx = dict(ctx or {})
        runtime_ctx.setdefault('provider', str(runtime_ctx.get('provider_id') or ''))
        return spec.handler(args or {}, runtime_ctx)

    run.__wrapped__ = spec.handler
    return run
