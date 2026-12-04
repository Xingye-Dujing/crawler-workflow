"""The operation audit ledger: one durable row per call that changes or spends.

``operations.run`` already printed a line to the ``ai.auditLog`` logger, which lands in the rotating
``logs/app.log`` — good for an operator reading along, useless as an answer to "what did that host do
to my machine?": the file rotates, mixes every subsystem and has no shape a caller can query. This
module writes the same fact as one JSON object per line under the account's data root, bounded by
size, and ``operation.audit`` reads it. ``operations.run`` is the ONE writer, so the two sinks cannot
disagree about what happened.

Nothing secret and nothing large: the argument summary already redacts key/token/password-like names
(``capabilities_kernel.operations.audit_summary``) and is cut short, and crawled text or file content
is never part of a record.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import UTC, datetime
from pathlib import Path

from i18n import t

logger = logging.getLogger('ai.auditLog')

FILE = 'audit.jsonl'
#: A bounded file: the ledger answers recent questions; older than that is the rotating log's job.
MAX_BYTES = 512 * 1024
KEEP_LINES = 400


def path() -> Path:
    """``<account>/audit.jsonl`` — resolved at CALL time, so a test that moves the data root agrees."""
    from runtime import paths

    return Path(paths.scope().data_dir) / FILE


def record(
    operation_id: str,
    *,
    caller: str = '',
    account: str = '',
    dry_run: bool = False,
    args_summary: str = '',
    result: str = 'ok',
    run_id: str = '',
) -> None:
    """File one row. Never raises: evidence must not be what fails the write it describes."""
    entry = {
        'ts': datetime.now(UTC).isoformat(timespec='seconds'),
        'operation': str(operation_id),
        'caller': str(caller or ''),
        'account': str(account or ''),
        'dry_run': bool(dry_run),
        'result': str(result or 'ok'),
        'run_id': str(run_id or ''),
        'args': str(args_summary or '')[:600],
    }
    try:
        target = path()
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('a', encoding='utf-8') as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + '\n')
        _trim(target)
    except OSError:
        logger.warning(t('ai.auditLedgerFailed'), exc_info=True)
    # The operator's copy, unchanged in shape: `grep operation=` still finds the same line.
    logger.info(
        t(
            'ai.operationAudit',
            operation=entry['operation'],
            caller=entry['caller'],
            account=entry['account'],
            dry_run=entry['dry_run'],
            result=entry['result'],
            args=entry['args'],
        )
    )


def _trim(target: Path) -> None:
    """Keep the ledger near ``MAX_BYTES`` by rewriting the newest ``KEEP_LINES`` lines."""
    try:
        if target.stat().st_size <= MAX_BYTES:
            return
        lines = target.read_text(encoding='utf-8').splitlines()[-KEEP_LINES:]
    except OSError:
        return
    tmp = target.with_name(f'{target.name}.tmp-{os.getpid()}')
    tmp.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    os.replace(tmp, target)


def tail(limit: int = 50, operation: str = '', caller: str = '') -> list[dict]:
    """The newest rows first, optionally for one operation id or one caller."""
    try:
        lines = path().read_text(encoding='utf-8').splitlines()
    except OSError:
        return []
    rows = []
    for line in lines:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        if operation and str(row.get('operation') or '') != operation:
            continue
        if caller and str(row.get('caller') or '') != caller:
            continue
        rows.append(row)
    rows.reverse()
    return rows[: max(1, int(limit))]
