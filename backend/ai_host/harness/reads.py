"""The read half of the facade: durable reads, product views, and the panel bootstrap.

Split out of the facade so neither file crosses the module ceiling, and because these methods share one
property: they answer from ``ai.db`` alone and never consult the legacy facade. ``HarnessWorkspace``
adds the turn verbs and the product reads on top; this mixin is the durable-storage half.
"""

from __future__ import annotations

import contextlib

from ai_host.harness.errors import HarnessError


class WorkspaceReads:
    """The durable-read half of a workspace.

    It owns the account binding and the store lookup, so the concrete workspace subclasses this
    mixin and adds only the turn verbs. Declaring them here (rather than assigning them in the
    subclass) keeps the mixin's contract visible to a reader and to a static check.
    """

    def __init__(self, host, account: str, service_factory=None, store=None, workspace_base=None):
        self._host = host
        self._account = str(account or 'default')
        self._factory = service_factory
        self._store = store
        self._workspace_base = workspace_base

    def _store_for_reads(self):
        if self._store is not None:
            return self._store
        from ai_host.harness.factory import store_for

        return store_for(self._account)

    # ── store-backed reads: explicit, so the legacy facade is not consulted at all ──────────────

    def turn(self, turn_id: str, account: str = '') -> dict:
        return self._store_for_reads().get_turn(turn_id, account or self._account)

    def turn_events(self, turn_id: str, after: int = 0) -> list[dict]:
        return self._store_for_reads().turn_events(turn_id, after)

    def steps(self, turn_id: str, account: str = '') -> list[dict]:
        store = self._store_for_reads()
        return store.steps(turn_id) if store.get_turn(turn_id, account or self._account) else []

    def pending(self, conversation_id: str, account: str = '') -> list[dict]:
        store = self._store_for_reads()
        if not conversation_id:
            return store.pending_calls_all(account or self._account)
        return store.pending_calls(conversation_id, account or self._account)

    def inbox(self, conversation_id: str, account: str = '') -> list[dict]:
        return self._store_for_reads().inbox(conversation_id, account or self._account)

    def conversations(self, account: str, *, query: str = '', archived: bool = False, limit: int = 50, offset: int = 0):
        return self._store_for_reads().list_conversations(
            account or self._account,
            query=query,
            archived=archived,
            limit=limit,
            offset=offset,
            project=self._project_root(),
        )

    def _project_root(self) -> str:
        """The open project's tag, asked at CALL time: the panel may switch while this facade lives."""
        from services.projects.store import active_root

        return active_root()

    def create_conversation(self, account: str, title: str = '', mode: str = 'build') -> dict:
        store = self._store_for_reads()
        row = store.create_conversation(account or self._account, title=title, project=self._project_root(), mode=mode)
        # A host without a local data dir (or a synthetic account in a test) still gets the row;
        # the folder is optional and a later ``/workspace`` request can bind one explicitly.
        with contextlib.suppress(HarnessError, ValueError):
            self.workspace(account or self._account, row['id']).ensure_default()
        return store.get_conversation(row['id'], account or self._account) or row

    def workspace(self, account: str = 'default', conversation_id: str = ''):
        """The conversation's working folder, as the routes read it."""
        from ai_host.harness.files import WorkspaceView

        base = self._workspace_base
        if base is None:
            from ai_host.harness.factory import data_dir_for

            base = data_dir_for(account or self._account) / 'workspaces'
        return WorkspaceView(self._store_for_reads(), account or self._account, conversation_id, base)

    def patch_conversation(self, conversation_id: str, account: str, **fields) -> dict:
        return self._store_for_reads().patch_conversation(conversation_id, account or self._account, **fields)

    def delete_conversation(self, conversation_id: str, account: str) -> bool:
        return self._store_for_reads().delete_conversation(conversation_id, account or self._account)

    def export_conversation(self, conversation_id: str, account: str, fmt: str = 'json') -> str:
        return self._store_for_reads().export_conversation(conversation_id, account or self._account, fmt)

    def messages(self, conversation_id: str) -> list[dict]:
        return self._store_for_reads().list_messages(conversation_id)

    def add_memory(self, account: str, text: str) -> dict:
        try:
            return self._store_for_reads().add_memory(account or self._account, text)
        except ValueError as exc:
            from i18n import t

            key = str(exc)
            # The store's caps refuse by key; the API's `error` is a sentence, never `memory.full`.
            message = t(key) if key.startswith('memory.') else key
            raise HarnessError(message, kind='refused', key=key) from exc

    def delete_memory(self, account: str, memory_id: str) -> bool:
        return self._store_for_reads().delete_memory(account or self._account, memory_id)

    def artifacts(self, account: str, conversation_id: str = '') -> list[dict]:
        return self._store_for_reads().list_artifacts(account or self._account, conversation_id)

    def add_file(
        self,
        account: str,
        name: str,
        path: str = '',
        size: int = 0,
        conversation_id: str = '',
        meta: dict | None = None,
    ) -> dict:
        return self._store_for_reads().add_file(account or self._account, name, path, size, conversation_id, meta)

    def files(self, account: str, conversation_id: str = '') -> list[dict]:
        return self._store_for_reads().list_files(account or self._account, conversation_id)

    def delete_file(self, account: str, file_id: str) -> bool:
        return self._store_for_reads().delete_file(account or self._account, file_id)

    def context_preview(self, query: str) -> dict:
        """The project section the composer may attach; the product builds its own facts string."""
        from ai.context import project_facts

        text = project_facts()
        return {
            'ok': True,
            'query': str(query or ''),
            'sections': [{'id': 'project', 'title': '项目事实', 'chars': len(text), 'text': text}],
        }

    def reference_candidates(self, account: str, query: str = '') -> list[dict]:
        """The composer's ``@`` picker: the host owns dataset/run/skill/file candidates."""
        return self._host.reference_candidates(account or self._account, query)

    @staticmethod
    def _adopt_live_models(provider_id: str) -> list:
        """This provider's own catalogue when it publishes one without a credential, else its rows.

        A gateway that ships models faster than this product releases (Go, Zen) is read live — but
        NOT on the bootstrap path: two HTTP calls there delayed the panel's first paint by seconds.
        The panel asks for the selected provider's list after it has painted, and the picked rows
        are adopted so the capability gate reads the same table the picker shows.
        """
        from ai.providers import registry

        provider = registry.PROVIDERS.get(str(provider_id or '').strip())
        if provider is None or not provider.spec.public_models:
            return registry.list_models(provider_id)
        try:
            rows = provider.list_models(timeout=4)
        except Exception:  # a catalogue read is an enrichment; the declared list still answers
            rows = []
        provider.adopt_models(rows)
        return rows or [model.to_dict() for model in provider.spec.models]

    def bootstrap(self, account: str = 'default', provider_id: str = '') -> dict:
        """Everything the panel paints on load, assembled from product sources and this store."""
        from ai import previews as product_previews
        from ai import skills as product_skills
        from ai import tools as product_tools
        from ai.providers import registry
        from panel_host import access as panel_access

        from services import python_runtime

        owner = account or self._account
        provider_id = provider_id or registry.ORDER[0]
        provider = registry.get_provider(provider_id)
        store = self._store_for_reads()
        # The panel paints the same set the turn will actually offer; an off panel's tools must
        # not read as callable here while the graph no longer carries them.
        off = panel_access.withdrawal(owner)
        return {
            'ok': True,
            # The browser keeps one preference entry per browser, not per account; the panel uses
            # this to drop a conversation id that belongs to the account it just left.
            'account': owner,
            'providers': registry.public_catalog(),
            'default_provider': provider_id,
            'models': [model.to_dict() for model in provider.spec.models],
            'skills': self.skills.list(owner),
            'context_sources': sorted(product_skills.CONTEXT_SOURCES),
            'preview_kinds': sorted(product_previews.registered_kinds()),
            'tools': [
                {'name': spec.name, 'description': spec.description, 'input_schema': spec.parameters}
                for name, spec in product_tools.TOOLS.items()
                if name not in off['tools']
            ],
            'conversations': self.conversations(owner, limit=20),
            'memories': store.list_memories(owner),
            'runtime': self._host.environment().capabilities(),
            'settings': self.settings.all(),
            'settings_schema': self.settings_schema(),
            'monitors': self.monitors.list(owner),
            'python': python_runtime.interpreter(),
            'workspace': self.workspace(owner).describe(),
            'scripts': store.list_scripts(owner),
        }

    @property
    def catalog(self):
        from ai_host.harness.catalog_view import CatalogView

        return CatalogView()

    def traces(self, turn_id: str, account: str = '') -> list[dict]:
        store = self._store_for_reads()
        return store.traces_for(turn_id) if store.get_turn(turn_id, account or self._account) else []

    def trace_tree(self, turn_id: str, account: str = '') -> dict:
        spans = [dict(span) for span in self.traces(turn_id, account)]
        nodes = {}
        for span in spans:
            span['children'] = []
            nodes[str(span.get('trace_id') or '')] = span
        by_parent: dict[str, list[dict]] = {}
        for span in nodes.values():
            by_parent.setdefault(str(span.get('parent') or ''), []).append(span)
        for span in nodes.values():
            span['children'] = by_parent.get(str(span.get('trace_id') or ''), [])
        roots = [span for span in nodes.values() if not str(span.get('parent') or '') or span['parent'] not in nodes]
        return {'turn_id': turn_id, 'spans': list(nodes.values()), 'roots': roots}

    def apply_artifact(self, account: str, artifact_id: str) -> dict:
        store = self._store_for_reads()
        artifact = store.get_artifact(str(artifact_id or ''))
        if not artifact or artifact.get('account') != (account or self._account):
            raise HarnessError('artifact.unknown', kind='not_found', key='artifact.unknown', detail=str(artifact_id))
        try:
            result = self._host.apply_artifact(artifact['kind'], artifact['payload'])
        except NotImplementedError as exc:
            # This product applies a proposal through its card (the page owns the canvas/chart
            # writer); the generic server door names that instead of failing as an internal error.
            from i18n import t

            raise HarnessError(
                t('ai.artifactClientApply'), kind='refused', key='ai.artifactClientApply', detail=str(exc)[:200]
            ) from exc
        store.mark_artifact(str(artifact_id or ''), 'applied')
        return {'ok': True, 'artifact_id': str(artifact_id or ''), 'result': result}

    def mark_artifact_applied(self, account: str, artifact_id: str) -> dict:
        """Record that the card's own apply succeeded (the page performed it)."""
        store = self._store_for_reads()
        artifact = store.get_artifact(str(artifact_id or ''))
        if not artifact or artifact.get('account') != (account or self._account):
            raise HarnessError('artifact.unknown', kind='not_found', key='artifact.unknown', detail=str(artifact_id))
        store.mark_artifact(str(artifact_id or ''), 'applied')
        return {'ok': True, 'artifact_id': str(artifact_id or '')}

    def command(self, name: str, *, account: str = 'default', conversation_id: str = '') -> dict:
        """The two slash commands this product uses; anything else is refused by name."""
        command = str(name or '').strip().lstrip('/')
        if command == 'skills':
            return {'ok': True, 'command': command, 'result': {'skills': self.skills.list(account or self._account)}}
        if command == 'status':
            store = self._store_for_reads()
            turn = store.active_turn(conversation_id, account or self._account) if conversation_id else {}
            return {'ok': True, 'command': command, 'result': {'turn': turn}}
        raise HarnessError('command.unknown', kind='bad_request', key='command.unknown', detail=command)

    @property
    def settings(self):
        from ai_host.harness.settings_view import SettingsView

        return SettingsView()

    def set_setting(self, key: str, value) -> dict:
        return self.settings.set(key, value)

    def settings_schema(self) -> list[dict]:
        return self.settings.schema()

    @property
    def skills(self):
        from ai_host.harness.skills_view import SkillsView

        return SkillsView(self._store_for_reads(), self._account)

    def save_skill(self, account: str, payload: dict) -> dict:
        return self.skills.save(payload, account or self._account)

    def fork_skill(self, account: str, skill_id: str) -> dict:
        return self.skills.fork(skill_id, account or self._account)

    def delete_skill(self, account: str, skill_id: str) -> bool:
        return self.skills.delete(skill_id, account or self._account)

    def providers(self) -> list[dict]:
        from ai.providers import registry

        from ai_host.harness import plugins

        rows = registry.public_catalog()
        for provider in plugins.provider_overlay(self._store_for_reads(), self._account).values():
            item = provider.public()
            item['local_available'] = True
            rows.append(item)
        return rows

    def provider(self, provider_id: str):
        """One provider: a pack installed by this account first, then the product catalog."""
        from ai.providers import registry

        from ai_host.harness import plugins

        return plugins.provider_for(self._store_for_reads(), provider_id, self._account) or registry.get_provider(
            provider_id
        )

    def provider_or_none(self, provider_id: str):
        """The same answer for a caller that only needs to know whether a key is required.

        An unknown id is not an error at the chat door: the turn refuses it later, with the message
        the panel already renders. This exists so that pre-check does not import an exception type.
        """
        try:
            return self.provider(provider_id)
        except Exception:
            return None

    def models(self, provider_id: str, api_key: str = '') -> list[dict]:

        from ai_host.harness import plugins

        provider = plugins.provider_for(self._store_for_reads(), provider_id, self._account)
        if provider is not None:
            return provider.list_models(api_key, '')
        return self._adopt_live_models(provider_id)

    def balance(self, provider_id: str, api_key: str = '') -> dict:
        from ai.providers import registry

        from ai_host.harness import plugins

        provider = plugins.provider_for(self._store_for_reads(), provider_id, self._account)
        if provider is None:
            provider = registry.get_provider(provider_id)
        value = provider.balance(api_key)
        if value is None:
            raise HarnessError('provider.noBalance', kind='capability', key='provider.noBalance', detail=provider_id)
        return {'ok': True, 'provider': provider_id, **value}

    def test_provider(self, provider_id: str, model: str = '', api_key: str = '') -> dict:
        import time

        from ai.providers import registry

        from ai_host.harness import plugins

        provider = plugins.provider_for(self._store_for_reads(), provider_id, self._account)
        if provider is None:
            provider = registry.get_provider(provider_id)
        chosen = model or (provider.spec.models[0].id if provider.spec.models else '')
        pieces = []
        started = time.monotonic()
        for item in provider.stream(
            {
                'model': chosen,
                'api_key': api_key,
                'system': 'You are a connection test.',
                'messages': [{'role': 'user', 'content': 'Reply with exactly: OK'}],
                'tools': [],
                'thinking': False,
                'web_search': False,
                'safety': 'high',
                'title': False,
                'max_tokens': 24,
                'timeout': 45,
                'cancel_event': None,
            }
        ):
            if item.get('type') == 'text_delta':
                pieces.append(str(item.get('text') or ''))
            if item.get('type') == 'done':
                break
        return {
            'ok': True,
            'provider': provider_id,
            'model': chosen,
            'latency_ms': int((time.monotonic() - started) * 1000),
            'reply': ''.join(pieces).strip()[:80],
        }

    @property
    def monitors(self):
        from ai_host.harness.monitors import Monitors

        return Monitors(self._store_for_reads(), self._account)

    def arm_monitor(self, account: str, conversation_id: str, conditions: dict) -> dict:
        from ai_host.harness.monitors import Monitors

        return Monitors(self._store_for_reads(), account or self._account).arm_for(account, conversation_id, conditions)

    def monitors_list(self, account: str) -> list[dict]:
        from ai_host.harness.monitors import Monitors

        return Monitors(self._store_for_reads(), account or self._account).list(account)

    def stop_monitor(self, account: str, monitor_id: str) -> bool:
        from ai_host.harness.monitors import Monitors

        return Monitors(self._store_for_reads(), account or self._account).stop(account, monitor_id)

    def plugins_list(self) -> list[dict]:
        from ai_host.harness import plugins

        return plugins.list_installed(self._store_for_reads(), self._account)

    def install_plugin(self, manifest: dict, account: str = 'default') -> dict:
        from ai_host.harness import plugins

        row = plugins.install(self._store_for_reads(), manifest, account or self._account)
        self._reset_engine()
        return row

    def toggle_plugin(self, plugin_id: str, account: str = 'default', enabled: bool = True) -> dict:
        from ai_host.harness import plugins

        row = plugins.toggle(self._store_for_reads(), plugin_id, account or self._account, enabled)
        self._reset_engine()
        return row

    def uninstall_plugin(self, plugin_id: str, account: str = 'default') -> bool:
        from ai_host.harness import plugins

        removed = plugins.uninstall(self._store_for_reads(), plugin_id, account or self._account)
        self._reset_engine()
        return removed

    @staticmethod
    def _reset_engine() -> None:
        """Drop compiled graphs so a plugin change is visible on the next turn, not after a restart."""
        from ai_host.harness.factory import reset

        reset()

    def recipe_catalog(self) -> list[dict]:
        from ai_host.harness.recipes import catalog

        return catalog()

    def start_recipe(self, conversation_id: str, recipe_id: str, account: str = 'default') -> dict:
        from ai_host.harness.recipes import RecipeRuns

        return RecipeRuns(self._store_for_reads(), conversation_id, account or self._account).ensure(recipe_id)

    def recipe_state(self, conversation_id: str, account: str = 'default') -> dict:
        from ai_host.harness.recipes import RecipeRuns

        return RecipeRuns(self._store_for_reads(), conversation_id, account or self._account).active()

    def skip_recipe_step(self, conversation_id: str, reason: str = '', account: str = 'default') -> dict:
        from ai_host.harness.recipes import RecipeRuns

        return RecipeRuns(self._store_for_reads(), conversation_id, account or self._account).skip(reason)
