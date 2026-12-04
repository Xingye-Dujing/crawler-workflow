"""The four helpers the inlined store needs, without pulling the engine's type module.

The store was written against the previous engine's ``types``/``util``/``fsm``. Those modules also carry the
tool, provider and turn types the product no longer uses, so copying them would re-import the engine
through the back door. These are the exact definitions the store calls, and nothing else.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

SKILL_ID_RE = re.compile(r'^[a-z][a-z0-9._-]{1,63}$')

#: The only state the store reads: a fresh turn starts at ``new``.
TURN = SimpleNamespace(start='new')


def new_id(prefix: str) -> str:
    return f'{prefix}_{uuid.uuid4().hex[:24]}'


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


def block_text(blocks) -> str:
    return ''.join(str(block.get('text') or '') for block in blocks or () if block.get('type') == 'text')


def message_text(message: dict) -> str:
    return block_text(message.get('blocks') or ())
