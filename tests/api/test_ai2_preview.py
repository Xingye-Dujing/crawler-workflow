"""The assistant-ui panel preview is served from the built bundle, next to the classic panel."""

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


def test_the_classic_panel_is_still_the_default_until_parity(client):
    """The switch is one batch: /ai2 must not quietly become the page's AI panel."""
    html = client.get('/').get_data(as_text=True)
    assert 'js/ai/features/chat.js' in html
    assert 'ai2/assets/' not in html
