"""Process-start recovery, one call per step.

``start_background_services`` used to spell both loops inline; they are product boot policy (which
accounts to sweep, what a restored queue does), not app wiring, and app.py is at its line budget.
Each helper is total: recovery must never keep the server from starting.
"""

import logging

logger = logging.getLogger(__name__)


def settle_stale_ai_turns() -> None:
    """A turn cannot outlive the process that streamed it.

    One left ``streaming`` makes the panel reattach to a stream nothing drives: its thread list never
    finishes loading and 停止 never answers. Same per-account rule as retention, and the same reason
    not to open a store that does not exist yet.
    """
    from ai_host.harness.factory import settle_interrupted_turns

    from i18n import t
    from services.accounts.service import accounts_mode, get_account_service

    try:
        if accounts_mode():
            for row in get_account_service().store.list_users():
                if row['status'] == 'active':
                    settle_interrupted_turns(row['user_id'])
        else:
            settle_interrupted_turns('default')
    except Exception as exc:  # recovery must never keep the server from starting
        logger.warning(t('misc.aiSettleFailed', err=exc), exc_info=True)


def restore_pending_runs() -> None:
    """A restart must not silently drop the requests the user already parked.

    …and it must not merely list them either. Each page was told “已排队”, so the restored requests
    go through the one start path — an idle slot starts the oldest immediately, a busy one leaves
    them parked for that run's own hand-off.
    """
    from engine.run.worker import start_next_queued
    from i18n import t
    from services.runs.queue import load_pending_queue

    restored = load_pending_queue()
    if not restored:
        return
    logger.info(t('run.queue_restored', n=restored))
    start_next_queued()
