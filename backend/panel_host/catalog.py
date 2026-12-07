"""The boot map: declarations + layout + host capabilities in one answer per account.

The map is the only wire between the server and either host. It carries ids, placement, renderer,
permissions, the contributions a panel makes and a named health state — never markup, never a
per-panel route list the client could call on its own.
"""

from __future__ import annotations

import hashlib
import json

from capabilities_kernel import panel

from panel_host import health, layout, profiles


def manifests(_account: str = '') -> tuple[panel.PanelManifest, ...]:
    """Every panel this host can draw. Installed packs join here once the pack kind lands."""
    return panel.manifests()


def _visible(manifest: panel.PanelManifest, host: str) -> bool:
    if host:
        return manifest.placement(host) is not None
    return True


def _placement(manifest: panel.PanelManifest, host: str):
    if host:
        return manifest.placement(host)
    return manifest.placement('island') or manifest.placement('classic') or manifest.placements[0]


def _order(manifest: panel.PanelManifest, host: str, row: dict) -> int:
    placement = _placement(manifest, host)
    return int(row['order'].get(manifest.id, placement.order))


def entry(manifest: panel.PanelManifest, host: str, row: dict, environment: dict) -> dict:
    placement = _placement(manifest, host)
    state = health.state(manifest, environment, set(row['hidden']))
    placements = [item.public() for item in manifest.placements if not host or item.host == host] or [
        placement.public()
    ]
    # Two different questions: ``withheld`` is a capability switch (the account hid the panel, or
    # the host cannot run it), ``enabled`` is a UI question that also honours the profile's set.
    # A profile that omits a panel narrows the rail; it must not withdraw the assistant's tools.
    withheld = state['state'] != 'active'
    in_profile = host == 'classic' or manifest.id in row['visible']
    return {
        **manifest.public(),
        'owner': 'builtin',
        'enabled': (not withheld) and in_profile,
        'withheld': withheld,
        'in_profile': in_profile,
        'health': state,
        'placements': placements,
        'order': _order(manifest, host, row),
    }


def boot(account: str = '', host: str = '', environment: dict | None = None) -> dict:
    environment = environment or {'kind': 'local_web', 'capabilities': {}}
    row = layout.effective(account)
    required = {item.id for item in manifests(account) for placement in item.placements if placement.required}
    row['visible'] = set(row['visible']) | required
    entries = [entry(manifest, host, row, environment) for manifest in manifests(account) if _visible(manifest, host)]
    entries.sort(key=lambda item: (item['order'], item['id']))
    live = [item for item in entries if not item['withheld']]
    payload = {
        'api': panel.API_VERSION,
        'profile': row['profile'],
        'active': row['active'],
        'environment': environment,
        'entries': entries,
        'commands': sorted({name for item in live for name in item['commands']}),
        'previews': sorted({name for item in live for name in item['previews']}),
        'tool_uis': sorted({name for item in live for name in item['tool_uis']}),
        'profiles': [{'id': row_id, 'label_key': profiles.LABELS[row_id]} for row_id in _profile_ids()],
    }
    if row.get('error'):
        payload['layout_error'] = row['error']
    payload['rev'] = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode('utf-8'),
    ).hexdigest()[:32]
    return payload


def _profile_ids() -> tuple[str, ...]:
    return tuple(profiles.PROFILES)


def find(account: str, panel_id: str, environment: dict | None = None) -> tuple[panel.PanelManifest, dict] | None:
    """One panel and its health for this account, or ``None`` (the caller words the refusal)."""
    environment = environment or {'kind': 'local_web', 'capabilities': {}}
    row = layout.effective(account)
    required = {item.id for item in manifests(account) for placement in item.placements if placement.required}
    row['visible'] = set(row['visible']) | required
    for manifest in manifests(account):
        if manifest.id == str(panel_id or ''):
            return manifest, entry(manifest, '', row, environment)
    return None
