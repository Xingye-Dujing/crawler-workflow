"""Product settings as the panel reads them: values plus the schema that renders the form.

The old engine kept a second settings file beside the product's. That file held engine-only keys
(turn parallelism, tool-round budgets) that lose their consumer when the engine goes; the product's
own ``runtime.settings`` is the one that survives. ``schema()`` emits the same entry shape the panel
already draws, so the form keeps working without a second renderer.
"""

from __future__ import annotations

from runtime import settings as product_settings

from ai_host.harness.errors import HarnessError


class SettingsView:
    def all(self) -> dict:
        return product_settings.all_settings()

    def get(self, key: str, default=None):
        value = product_settings.get_setting(str(key or ''))
        return default if value is None else value

    def set(self, key: str, value) -> dict:
        values, warnings = product_settings.save_settings({str(key or ''): value})
        if warnings:
            raise HarnessError(str(warnings[0]), kind='refused', key='setting.invalid', detail=str(warnings[0]))
        return {'key': str(key or ''), 'value': values.get(str(key or ''))}

    def schema(self) -> list[dict]:
        return [
            {
                'key': item.key,
                'default': item.default,
                'kind': item.kind,
                'choices': list(item.choices),
                'minimum': item.minimum or 0,
                'maximum': item.maximum or 0,
                'group': item.group,
                'label_key': item.label,
                'hint_key': item.hint,
                'secret': bool(item.secret),
            }
            for item in product_settings.SETTINGS
        ]
