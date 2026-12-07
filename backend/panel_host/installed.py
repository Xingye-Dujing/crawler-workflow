"""Installed panel packs, read as the same PanelManifest a built-in declares.

The pack's entries are validated by ``extensions.manifest`` at install; this module only turns a
ledger row into the host's contract, so the boot map has one entry shape for both owners.
"""

from __future__ import annotations

from capabilities_kernel import panel


def _manifest(entry: dict) -> panel.PanelManifest:
    placement = entry.get('placement') or {}
    return panel.PanelManifest(
        id=str(entry.get('id') or ''),
        title_key='',
        title=str(entry.get('title') or entry.get('id') or ''),
        category='plugin',
        placements=(
            panel.Placement(
                host=str(placement.get('host') or ''),
                region=str(placement.get('region') or ''),
                order=int(placement.get('order') or 100),
                renderer=str(entry.get('renderer') or 'schema'),
                min_width=int(placement.get('min_width') or 0),
            ),
        ),
        capabilities=tuple(str(item) for item in entry.get('capabilities') or ()),
        permissions=tuple(str(item) for item in entry.get('permissions') or ()),
        resources=tuple(str(item) for item in entry.get('resources') or ()),
        actions=tuple(str(item) for item in entry.get('actions') or ()),
        schema=dict(entry.get('schema') or {}),
    )


def rows(account: str) -> list[dict]:
    """Every panel an installed pack declares: ``{manifest, owner, enabled, client, client_file}``.

    ``client`` is the relative JS file of a local client half; ``client_file`` is its resolved
    absolute path, or '' when it is missing (the boot map then reports ``client_missing``). A
    disabled pack's panels are returned too, so the Plugins panel can explain them instead of
    making them vanish.
    """
    from services import plugins
    from services.plugins import code as plugin_code

    out = []
    for pack_id, row in plugins.rows(account).items():
        manifest = row.get('manifest')
        if isinstance(manifest, str):
            import json

            try:
                manifest = json.loads(manifest)
            except ValueError:
                manifest = {}
        if not isinstance(manifest, dict) or str(manifest.get('kind') or '') != 'panel-pack':
            continue
        for entry in manifest.get('panels') or ():
            if not isinstance(entry, dict):
                continue
            try:
                built = _manifest(entry)
            except (TypeError, ValueError):
                continue
            # Only a `client` renderer has a browser half; a stray field on a data panel is not code
            # and must not turn its health into `client_missing`. Install refuses it (named), and a
            # pack stored before that rule still answers as the schema panel it declared.
            client = str(entry.get('client') or '') if str(entry.get('renderer') or 'schema') == 'client' else ''
            client_file = ''
            if client:
                try:
                    client_file = str(plugin_code.resolve(plugin_code.root_for(account), client, suffix='.js'))
                except ValueError:
                    client_file = ''
            out.append(
                {
                    'manifest': built,
                    'owner': str(pack_id),
                    'enabled': bool(row.get('enabled')),
                    'client': client,
                    'client_file': client_file,
                }
            )
    return out
