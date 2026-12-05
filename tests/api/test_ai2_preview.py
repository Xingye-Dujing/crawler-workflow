"""The assistant-ui island is the page's AI panel, served from the built bundle through stable routes."""

from __future__ import annotations

import re
from pathlib import Path


def test_ai2_serves_the_built_panel_and_its_assets(client):
    response = client.get('/ai2')
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert '/ai2/assets/' in html
    # The document revalidates; a stale panel is as misleading as a stale index.html.
    assert response.headers['Cache-Control'] == 'no-cache'

    asset = re.search(r'src="(/ai2/assets/[^"]+\.js)"', html)
    assert asset is not None
    built = Path(client.application.static_folder) / asset.group(1).removeprefix('/')
    assert built.is_file(), f'the built bundle is missing: {built}'

    served = client.get(asset.group(1))
    assert served.status_code == 200
    assert 'javascript' in served.content_type


def test_the_page_mounts_the_island_through_the_manifest_routes(client):
    """`index.html` holds no AI panel of its own: the bundle names come from the build manifest, so a
    rebuild can never leave the page pointing at a hash that no longer exists."""
    html = client.get('/').get_data(as_text=True)
    assert 'id="ai-root"' in html
    assert '/assistant/island.js' in html
    assert '/assistant/island.css' in html
    assert 'js/ai/' not in html
    assert 'js/ai-workspace.js' not in html

    script = client.get('/assistant/island.js')
    assert script.status_code == 200
    assert 'javascript' in script.content_type
    # The shim is a pointer to the build, not content: a cached copy after a rebuild imported the
    # deleted hash and the panel mounted nowhere (an empty #ai-root) until a hard refresh.
    assert script.headers['Cache-Control'] == 'no-cache'
    # The shim imports the hashed entry by its absolute path: the entry's chunk imports are
    # relative (``from"./npm-react-<hash>.js"``), which only resolve under /ai2/assets/.
    shim = script.get_data(as_text=True).strip()
    assert shim.startswith('import "/ai2/assets/') and shim.endswith('.js";'), shim
    entry = shim.split('"')[1].removeprefix('/')
    built = Path(client.application.static_folder) / entry
    assert built.is_file(), f'the island entry is missing: {built}'
    assert 'from"./' in built.read_text(encoding='utf-8'), 'the shim is what makes those imports resolve'
    style = client.get('/assistant/island.css')
    assert style.status_code == 200
    assert 'css' in style.content_type
