"""The assistant-ui island is the page's AI panel, served from the built bundle through stable routes."""

from __future__ import annotations

import re
from pathlib import Path


def test_ai2_serves_the_built_panel_and_its_assets(client):
    # The bundle's own URLs are relative; `/ai2` without the slash would resolve them at `/assets`.
    redirect = client.get('/ai2')
    assert redirect.status_code == 308
    assert redirect.headers['Location'].endswith('/ai2/')
    query = client.get('/ai2?chrome=dock')
    assert query.headers['Location'].endswith('/ai2/?chrome=dock'), 'the preview mode must survive'
    response = client.get('/ai2/')
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    # A relative base keeps /ai2/assets reachable both at /ai2 and at /crawler/ai2.
    assert 'src="./assets/' in html
    # The document revalidates; a stale panel is as misleading as a stale index.html.
    assert response.headers['Cache-Control'] == 'no-cache'

    asset = re.search(r'src="(\./assets/[^"]+\.js)"', html)
    assert asset is not None
    built = Path(client.application.static_folder) / 'ai2' / asset.group(1).removeprefix('./')
    assert built.is_file(), f'the built bundle is missing: {built}'

    served = client.get('/ai2/' + asset.group(1).removeprefix('./'))
    assert served.status_code == 200
    assert 'javascript' in served.content_type


def test_the_page_mounts_the_island_through_the_manifest_routes(client):
    """`index.html` holds no AI panel of its own: the bundle names come from the build manifest, so a
    rebuild can never leave the page pointing at a hash that no longer exists."""
    html = client.get('/').get_data(as_text=True)
    assert 'id="ai-root"' in html
    # Both assets are mounted from the page's own base: the /crawler reverse proxy routes only
    # that prefix, so a root-absolute /assistant/... reaches a neighbour (a live 404).
    assert 'id="ai-island-style"' in html
    assert "base + '/assistant/island.js'" in html
    assert "base + '/assistant/island.css'" in html
    assert 'js/ai/' not in html
    assert 'js/ai-workspace.js' not in html

    script = client.get('/assistant/island.js')
    assert script.status_code == 200
    assert 'javascript' in script.content_type
    # The shim is a pointer to the build, not content: a cached copy after a rebuild imported the
    # deleted hash and the panel mounted nowhere (an empty #ai-root) until a hard refresh.
    assert script.headers['Cache-Control'] == 'no-cache'
    # The shim imports the hashed entry by a path relative to /assistant/, so the same module works
    # at /assistant/island.js and /crawler/assistant/island.js. The entry's own chunk imports are
    # relative (``from"./npm-react-<hash>.js"``), which resolve under /ai2/assets/ either way.
    shim = script.get_data(as_text=True).strip()
    assert shim.startswith('import "../ai2/assets/') and shim.endswith('.js";'), shim
    entry = shim.split('"')[1].removeprefix('../ai2/')
    built = Path(client.application.static_folder) / 'ai2' / entry
    assert built.is_file(), f'the island entry is missing: {built}'
    assert 'from"./' in built.read_text(encoding='utf-8'), 'the shim is what makes those imports resolve'
    style = client.get('/assistant/island.css')
    assert style.status_code == 200
    assert 'css' in style.content_type
