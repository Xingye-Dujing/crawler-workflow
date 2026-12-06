"""One term source per file, and the one entry shape every source answers with.

A definition is a claim about the outside world, so an entry carries where it came from and when it was
read — the assistant may repeat the sentence, and the user must be able to open the page it came from.
``None`` from a source means "this source has no entry for that term" (a real answer), never "the read
failed": a failure raises and is recorded by the runner.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TermSource:
    """``fetch(term, session, deadline)`` answers one entry or ``None``."""

    id: str
    label: str
    fetch: object
    language: str = 'zh'
    note: str = ''
