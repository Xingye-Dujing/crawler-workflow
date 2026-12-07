"""The boot map: declarations + layout + host capabilities in one answer per account.

The map is the only wire between the server and either host. It carries ids, placement, renderer,
permissions, the contributions a panel makes and a named health state — never markup, never a
per-panel route list the client could call on its own.

A panel comes from one of two owners: the built-in tree, or an installed ``panel-pack``. Both are
the same ``PanelManifest``; only the extra facts (owner, client half, pack enabled) differ.
"""

from __future__ import annotations

import contextlib
import hashlib
import json

from capabilities_kernel import panel

from panel_host import health, layout, profiles


def sources(account: str = '') -> list[dict]:
    """Every declared panel with its owner: ``{manifest, owner, enabled, client, client_file}``."""
    from panel_host import installed

    out = [
        {'manifest': manifest, 'owner': 'builtin', 'enabled': True, 'client': '', 'client_file': ''}
        for manifest in panel.manifests()
    ]
    # An unreadable plugin ledger must not take the whole panel list down: the map still has
    # the built-ins, and the Plugins panel reports the ledger itself.
    with contextlib.suppress(ValueError):
        out.extend(installed.rows(account))
    return out


def manifests(account: str = '') -> tuple[panel.PanelManifest, ...]:
    """Every panel this host can draw (built-in and installed)."""
    return tuple(row['manifest'] for row in sources(account))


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


def entry(source: dict, host: str, row: dict, environment: dict) -> dict:
    manifest = source['manifest']
    placement = _placement(manifest, host)
    state = health.state(manifest, environment, set(row['hidden']))
    if not source.get('enabled', True):
        state = {'state': 'disabled'}
    elif source.get('client') and str(environment.get('kind') or '') == 'cloud':
        state = {'state': 'failed', 'reason': 'cloud_refused'}
    elif source.get('client') and not source.get('client_file'):
        state = {'state': 'failed', 'reason': 'client_missing'}
    placements = [item.public() for item in manifest.placements if not host or item.host == host] or [
        placement.public()
    ]
    # Two different questions: ``withheld`` is a capability switch (the account hid the panel, or
    # the host cannot run it), ``enabled`` is a UI question that also honours the profile's set.
    # A profile narrows the rail; it must not withdraw the assistant's tools. An installed panel is
    # the user's own choice, so the product's profile does not hide it.
    withheld = state['state'] != 'active'
    in_profile = host == 'classic' or source['owner'] != 'builtin' or manifest.id in row['visible']
    return {
        **manifest.public(),
        'owner': source['owner'],
        'enabled': (not withheld) and in_profile,
        'withheld': withheld,
        'in_profile': in_profile,
        'health': state,
        'client': f'/api/panels/{manifest.id}/client.js' if source.get('client_file') else '',
        'placements': placements,
        'order': _order(manifest, host, row),
    }


def _layout_row(account: str) -> dict:
    row = layout.effective(account)
    required = {item.id for item in manifests(account) for placement in item.placements if placement.required}
    row['visible'] = set(row['visible']) | required
    return row


def _host_view(host: str) -> str:
    """'' is the every-host view; ``'all'`` is the caller-facing spelling of the same thing.

    The HTTP route and the ``panel.list`` operation both reach ``boot``, so the sentinel is
    translated here once instead of in each caller (a second translation had made
    ``host=all`` answer with no panels at all).
    """
    value = str(host or '')
    return '' if value == 'all' else value


def boot(account: str = '', host: str = '', environment: dict | None = None) -> dict:
    host = _host_view(host)
    environment = environment or {'kind': 'local_web', 'capabilities': {}}
    row = _layout_row(account)
    entries = [
        entry(source, host, row, environment) for source in sources(account) if _visible(source['manifest'], host)
    ]
    entries.sort(key=lambda item: (item['order'], item['id']))
    payload = {
        'api': panel.API_VERSION,
        'profile': row['profile'],
        'active': row['active'],
        'environment': environment,
        'entries': entries,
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
    row = _layout_row(account)
    for source in sources(account):
        if source['manifest'].id == str(panel_id or ''):
            return source['manifest'], entry(source, '', row, environment)
    return None


def client_file(account: str, panel_id: str) -> str:
    """The absolute JS file of a panel's client half, or '' (missing, or not a client panel)."""
    for source in sources(account):
        if source['manifest'].id == str(panel_id or ''):
            return str(source.get('client_file') or '')
    return ''
