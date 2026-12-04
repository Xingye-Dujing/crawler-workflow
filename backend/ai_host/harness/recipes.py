"""Recipe runs: an ordered plan whose progress is proved by a tool result, never by the model's word.

The declaration stays in ``ai/recipes.py``; this module owns only the run: which step is current, what
evidence closed it, and what the panel shows. The harness advances a run from the same ``tool_result``
event the panel receives, so a step cannot be marked done by prose.

Unlike the old implementation there is no tool masking here: the harness offers the full vocabulary
every turn. Masking a small model into one tool was the old engine's way of preventing skips; the
recipe now records the order and the evidence, and a skipped step stays visible in the report.
"""

from __future__ import annotations

from ai.recipes import RECIPES

from ai_host.harness.errors import HarnessError

EVIDENCE_KEYS = ('ok', 'id', 'dataset_id', 'run_id', 'name', 'status', 'count', 'rows', 'errors', 'valid')
MAX_EVIDENCE_CHARS = 2000


def _declared() -> dict[str, dict]:
    return {str(row.get('id') or ''): row for row in RECIPES}


def catalog() -> list[dict]:
    return [
        {
            'id': row['id'],
            'title': row.get('title') or row['id'],
            'steps': [
                {'id': step['id'], 'title': step.get('title') or step['id'], 'tool': step['tool']}
                for step in row['steps']
            ],
        }
        for row in RECIPES
    ]


class RecipeRuns:
    def __init__(self, store, conversation_id: str, account: str):
        self.store = store
        self.conversation_id = str(conversation_id or '')
        self.account = str(account or 'default')

    def catalog(self) -> list[dict]:
        return catalog()

    def _recipe(self, recipe_id: str) -> dict | None:
        return _declared().get(str(recipe_id or ''))

    def _step(self, recipe: dict | None, index: int) -> dict | None:
        steps = (recipe or {}).get('steps') or []
        return steps[index] if 0 <= index < len(steps) else None

    def ensure(self, recipe_id: str) -> dict:
        active = self.store.active_recipe_run(self.conversation_id, self.account)
        if active:
            if recipe_id and active.get('recipe_id') != recipe_id:
                raise HarnessError(
                    'recipe.busy', kind='refused', key='recipe.busy', detail=str(active.get('recipe_id') or '')
                )
            return self.public(active)
        if not recipe_id:
            return {}
        if self._recipe(recipe_id) is None:
            raise HarnessError('recipe.unknown', kind='bad_request', key='recipe.unknown', detail=recipe_id)
        return self.public(self.store.start_recipe_run(self.account, self.conversation_id, recipe_id))

    def active(self) -> dict:
        run = self.store.active_recipe_run(self.conversation_id, self.account)
        return self.public(run) if run else {}

    def public(self, run: dict) -> dict:
        recipe = self._recipe(run.get('recipe_id') or '')
        if recipe is None:
            return {}
        evidence = self.store.recipe_evidence(run.get('id') or '')
        by_step = {str(row.get('step_id') or ''): str(row.get('kind') or '') for row in evidence}
        index = int(run.get('step_index') or 0)
        status = str(run.get('status') or 'running')
        steps = []
        for position, step in enumerate(recipe['steps']):
            if step['id'] in by_step:
                step_status = by_step[step['id']]
            elif position == index and status == 'running':
                step_status = 'current'
            else:
                step_status = 'pending'
            steps.append(
                {
                    'id': step['id'],
                    'title': step.get('title') or step['id'],
                    'tool': step['tool'],
                    'requires': list(step.get('requires') or []),
                    'status': step_status,
                }
            )
        current = None
        if status == 'running':
            step = self._step(recipe, index)
            if step is not None:
                current = {
                    'id': step['id'],
                    'title': step.get('title') or step['id'],
                    'tool': step['tool'],
                    'requires': list(step.get('requires') or []),
                }
        return {
            'run_id': run.get('id') or '',
            'recipe_id': recipe['id'],
            'title': recipe.get('title') or recipe['id'],
            'status': status,
            'step_index': index,
            'current': current,
            'steps': steps,
        }

    def _advance(self, run: dict, reason: str) -> dict:
        recipe = self._recipe(run.get('recipe_id') or '') or {'steps': []}
        index = int(run.get('step_index') or 0) + 1
        updated = self.store.update_recipe_run(
            run['id'],
            run.get('account') or self.account,
            step_index=index,
            status='done' if index >= len(recipe['steps']) else '',
        )
        updated['advanced'] = reason
        return self.public(updated)

    def observe(self, tool: str, content, is_error: bool) -> dict | None:
        """Close the current step when the tool that ran is the one it names."""
        run = self.store.active_recipe_run(self.conversation_id, self.account)
        if not run:
            return None
        state = self.public(run)
        current = state.get('current') or {}
        if not current or current.get('tool') != tool:
            return state
        step = self._step(self._recipe(run.get('recipe_id') or ''), int(run.get('step_index') or 0))
        if step is None:
            return state
        payload = None
        if isinstance(content, dict):
            payload = {key: content[key] for key in EVIDENCE_KEYS if key in content}
        if len(str(payload)) > MAX_EVIDENCE_CHARS:
            payload = {'truncated': True, 'keys': sorted(content)[:12]}
        if is_error:
            self.store.add_recipe_evidence(run['id'], step['id'], tool, 'failed', payload)
            return self.public(self.store.get_recipe_run(run['id'], self.account))
        self.store.add_recipe_evidence(run['id'], step['id'], tool, 'done', payload)
        return self._advance(run, 'done')

    def skip(self, reason: str = '') -> dict:
        run = self.store.active_recipe_run(self.conversation_id, self.account)
        if not run:
            raise HarnessError('recipe.none', kind='bad_request', key='recipe.none')
        step = self._step(self._recipe(run.get('recipe_id') or ''), int(run.get('step_index') or 0))
        if step is None:
            raise HarnessError('recipe.done', kind='refused', key='recipe.done')
        self.store.add_recipe_evidence(
            run['id'], step['id'], step['tool'], 'skipped', {'reason': str(reason or '')[:200]}
        )
        return self._advance(run, 'skipped')
