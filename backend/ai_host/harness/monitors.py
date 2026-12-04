"""Run monitors: arm, list, stop, and the delivery queue the dock polls.

No polling thread and no event subscription live here. The previous engine exposed a ``publish_event``
door, but nothing in this product ever called it, so the delivery table has always been empty; adding
a poller now would invent behaviour the panel has never seen. What the product does use — arming a
monitor, listing the armed ones, stopping one, and reading/acking whatever the queue holds — is what
this module implements, with the same rules the old ``Monitors`` enforced.
"""

from __future__ import annotations

from ai.monitors import public_delivery, public_monitor

from ai_host.harness.errors import HarnessError

#: The product's own run events; the old host mapped exactly these into monitor deliveries.
EVENTS = ('run.started', 'node.finished', 'run.finished', 'run.log')
_SUBSCRIBED = False


def _matches(conditions: dict, event: str, payload: dict) -> bool:
    wanted = conditions.get('events') or []
    if wanted and event not in wanted:
        return False
    subject = str(conditions.get('subject') or conditions.get('run_id') or '')
    if subject and subject != '*' and str(payload.get('run_id') or '') != subject:
        return False
    statuses = conditions.get('statuses') or []
    if statuses and str(payload.get('status') or '') not in statuses:
        return False
    needle = str(conditions.get('console_contains') or '')
    if needle and needle not in str(payload.get('line') or ''):
        return False
    try:
        min_rows = int(conditions.get('min_rows') or 0)
    except (TypeError, ValueError):
        min_rows = 0
    return not (min_rows and int(payload.get('rows') or 0) < min_rows)


def _on_run_event(payload: dict) -> None:
    """One run fact -> one durable delivery. The mapping lives here now that the host is gone."""
    event = str(payload.get('event') or '')
    if event not in EVENTS:
        return
    from runtime import account_context

    from ai_host.harness.factory import store_for

    current = account_context.current()
    account = str(getattr(current, 'user_id', '') or 'default')
    store = store_for(account)
    for monitor in store.list_monitors(account):
        conditions = monitor.get('conditions') or {}
        if not _matches(conditions, event, payload):
            continue
        pending = store.pending_deliveries(account)
        if sum(1 for item in pending if item.get('monitor_id') == monitor['id']) >= int(
            conditions.get('max_triggers') or 20
        ):
            store.stop_monitor(account, monitor['id'])
            continue
        store.add_delivery(
            account,
            monitor['id'],
            {
                'kind': 'monitor',
                'event': event,
                'subject': str(payload.get('run_id') or ''),
                'run_id': str(payload.get('run_id') or ''),
                'status': str(payload.get('status') or ''),
                'counts': {key: int(payload.get(key) or 0) for key in ('rows', 'done', 'total', 'failed', 'skipped')},
                'fields': {
                    key: str(payload.get(key) or '')
                    for key in ('run_id', 'workflow', 'node_id', 'label', 'status', 'outcome')
                },
                'monitor_id': monitor['id'],
                'note': conditions.get('note', ''),
            },
        )


def start() -> None:
    """Subscribe once to the product's run events."""
    global _SUBSCRIBED
    if _SUBSCRIBED:
        return
    from runtime import run_events

    run_events.subscribe(_on_run_event)
    _SUBSCRIBED = True


class Monitors:
    def __init__(self, store, account: str):
        self.store = store
        self.account = str(account or 'default')
        start()

    def validate(self, conditions: dict) -> dict:
        conditions = dict(conditions or {})
        if not conditions.get('subject') and not conditions.get('run_id'):
            raise HarnessError('monitor.noSubject', kind='refused', key='monitor.noSubject')
        conditions.setdefault('events', ['finished', 'failed'])
        try:
            conditions['max_triggers'] = max(1, int(conditions.get('max_triggers') or 20))
        except (TypeError, ValueError) as exc:
            raise HarnessError('monitor.badMax', kind='refused', key='monitor.badMax') from exc
        return conditions

    def arm(self, conversation_id: str, conditions: dict) -> dict:
        return self.store.create_monitor(self.account, str(conversation_id or ''), self.validate(conditions))

    def list(self, account: str = '', status: str = '') -> list[dict]:
        return self.store.list_monitors(account or self.account, status=status or 'active')

    def stop(self, account: str, monitor_id: str) -> bool:
        return self.store.stop_monitor(account or self.account, str(monitor_id or ''))

    def arm_for(self, account: str, conversation_id: str, conditions: dict) -> dict:
        return self.store.create_monitor(account or self.account, str(conversation_id or ''), self.validate(conditions))

    def pending(self, account: str = '') -> list[dict]:
        return self.store.pending_deliveries(account or self.account)

    def ack(self, account: str, delivery_id: str) -> bool:
        return self.store.ack_delivery(account or self.account, str(delivery_id or ''))

    def public(self, row: dict) -> dict:
        return public_monitor(row)

    def delivery(self, row: dict, monitor: dict | None = None) -> dict:
        return public_delivery(row, monitor)
