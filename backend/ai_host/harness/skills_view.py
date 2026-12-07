"""The skill list the panel shows: built-ins, enabled plugin packs, and this account's own skills.

Declarations stay in ``ai/skills.py``; this module only joins the three sources and writes the user
ones to the store. A built-in and a user skill may share a name in the list, but a user skill may not
shadow a built-in id — the editor must not overwrite code with data.
"""

from __future__ import annotations

from ai import skill_policy
from ai.types import SkillSpec

from ai_host.harness import plugins
from ai_host.harness.errors import HarnessError


class SkillsView:
    def __init__(self, store, account: str):
        self.store = store
        self.account = str(account or 'default')

    def _declared(self, account: str) -> dict:
        rows = dict(skill_policy.all_skills())
        rows.update(plugins.skill_overlay(self.store, account))
        return rows

    def list(self, account: str = '') -> list[dict]:
        owner = account or self.account
        # A skill whose panel is switched off is not offered: the harness prunes its file and the
        # turn refuses to pin it, so listing it here would be a third opinion.
        from panel_host import access

        off = access.disabled_skills(owner)
        rows = [spec.to_public() for name, spec in self._declared(owner).items() if name not in off]
        seen = {row['id'] for row in rows}
        for row in self.store.list_user_skills(owner):
            payload = dict(row.get('manifest') or {})
            payload.setdefault('id', row.get('id') or '')
            payload.setdefault('builtin', False)
            if payload['id'] and payload['id'] not in seen:
                rows.append(payload)
                seen.add(payload['id'])
        return rows

    def save(self, payload: dict, account: str = '') -> dict:
        from ai_host.store._compat import SKILL_ID_RE
        from i18n import t

        owner = account or self.account
        manifest = dict(payload or {})
        identifier = str(manifest.get('id') or '').strip()
        if not identifier:
            raise HarnessError(t('skill.idRequired'), kind='bad_request', key='skill.idRequired')
        if not SKILL_ID_RE.match(identifier):
            raise HarnessError(t('skill.idInvalid'), kind='bad_request', key='skill.idInvalid', detail=identifier)
        if identifier in self._declared(owner):
            raise HarnessError(
                t('skill.builtinConflict'), kind='refused', key='skill.builtinConflict', detail=identifier
            )
        if str(manifest.get('prompt') or '').strip().startswith(('import ', 'from ')):
            raise HarnessError(t('skill.codeRefused'), kind='bad_request', key='skill.codeRefused')
        return self.store.save_skill(owner, manifest)

    def fork(self, skill_id: str, account: str = '') -> dict:
        owner = account or self.account
        source = self._declared(owner).get(str(skill_id or ''))
        if source is None:
            user = {row.get('id'): row for row in self.store.list_user_skills(owner)}.get(str(skill_id or ''))
            if user is None:
                raise HarnessError('skill.unknown', kind='not_found', key='skill.unknown', detail=str(skill_id))
            source = SkillSpec(
                id=str(user.get('id') or ''),
                name_key=str(user.get('id') or ''),
                description_key=str(user.get('id') or ''),
                prompt=str((user.get('manifest') or {}).get('prompt') or ''),
                name=str((user.get('manifest') or {}).get('name') or ''),
                description=str((user.get('manifest') or {}).get('description') or ''),
                builtin=False,
            )
        copy_id = f'{source.id}_copy'
        manifest = {
            'id': copy_id,
            'name': f'{source.name or source.id} (副本)',
            'description': source.description,
            'prompt': source.prompt,
            'context': list(source.context),
            'tools': list(source.tools),
            'keywords': list(source.keywords),
            'suggested': list(source.suggested),
            'builtin': False,
        }
        return self.store.save_skill(owner, manifest)

    def delete(self, skill_id: str, account: str = '') -> bool:
        owner = account or self.account
        if str(skill_id or '') in self._declared(owner):
            raise HarnessError(
                'skill.builtinReadOnly', kind='refused', key='skill.builtinReadOnly', detail=str(skill_id)
            )
        return self.store.delete_skill(owner, str(skill_id or ''))
