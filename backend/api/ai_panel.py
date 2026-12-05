"""The assistant-ui panel's preview page.

The bundle lives in ``backend/static/ai2`` (built by ``ai_ui``); Flask serves its files through the
normal static route and this Blueprint answers the one document URL. The classic page stays the
default until the panel reaches parity (ADR-007 revision).
"""

from __future__ import annotations

import os

from flask import Blueprint, current_app, send_from_directory

bp = Blueprint('ai_panel', __name__)


@bp.get('/ai2')
@bp.get('/ai2/')
def preview():
    return send_from_directory(os.path.join(current_app.static_folder, 'ai2'), 'index.html')
