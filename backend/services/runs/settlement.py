"""Settling run records: what a stopped or abandoned run leaves behind, and who may say so.

Three of these are the difference between an honest panel and a lying one, and each was found by
a measurement, not by reading the code:

* :func:`mark_records_stopping` — 停止 answered the user immediately, but the worker still owed
  every record a verdict and that debt measurably takes tens of seconds; a row reading 运行中
  long after the button said 正在停止 is heard as “停止没作用”.
* :func:`settle_orphaned_records` — ``promote_stale_runs`` used to run only at startup, so a
  record whose thread died with the window stayed on 运行中 until a restart; measured, the
  restart was faster than 停止, which is how the gap surfaced.
* :func:`reject_live_run` — deleting a run mid-flight pulls the rows and cursor out from under
  its writer. It must answer yes for as long as the worker's thread is alive, not merely while
  ``running`` is set, because after 停止 that is exactly the window where deleting hurts most.

``execute_lock`` lives in :mod:`state`: it is the same lock that claims a run, and a settle that
did not take it could settle a row a run an instant older had just opened.

The two lock-ledger functions are here for the same reason they are asked next to a settle: a
pin whose record is gone is state an abandoned path left behind, and every sweep — automatic or
manual — has to ask the same question about what the user pinned.
"""

import contextlib
import logging
import os

from runtime import account_context
from runtime.settings import get_setting
from runtime.state import _completed_lock, add_log, execute_lock, execution_state, history_service, live_run_ids
from runtime.stores import get_housekeeper, get_run_store, owner_state

from i18n import t
from services import lock_store
from services.ingest.lifecycle import close_login_browser

logger = logging.getLogger(__name__)

#: How long a browser gets to close itself before 停止 kills its driver process.
#: Measured, the graceful answer is the fast one when it can be given at all: an idle
#: session quits in well under a second. What it can NEVER do is interrupt a command
#: already running — ``driver.quit()`` is an in-band request that chromedriver queues
#: *behind* the worker's own, so a Stop that waited on it watched the worker finish its
#: 40.0 s page load (or its 30.0 s in-page fetch) first. The kill is what ends a crawl;
#: this is only the grace given to a browser that is already done.
STOP_QUIT_GRACE = 0.8


def close_active_crawlers(quit_timeout: float = 3.0, run_id=None):
    """Close the login/crawl browsers of live sessions, one at a time.

    Used to run `taskkill /F /IM chromedriver.exe` — which killed every
    chromedriver on the machine, taking down unrelated Selenium apps and test
    runs. Each registered crawler is now quit with a bounded grace, and only a
    driver that ignores it is force-killed — by PID, tree included, so the
    chrome children of *this* session die with it.

    ``run_id`` narrows the sweep to ONE record. With no id it closes every browser that no live run
    owns (see ``ActiveCrawlers.closeable``): this runs on a side thread that can outlive the stop by
    a reaper's 12 s join, and by then the queue may have started the next run — closing that run's
    browser failed a crawl nobody had stopped.
    """
    registry = execution_state['active_crawlers']
    for crawler in registry.for_run(run_id) if run_id else registry.closeable():
        close_login_browser(crawler, quit_timeout=quit_timeout)


def mark_records_stopping() -> None:
    """Flip the records this run owns from 运行中 to 正在停止, on this thread.

    The worker still owes each of them a verdict, and measured, that debt can take
    tens of seconds to pay. A row that reads 运行中 for that long after the button said
    正在停止 is read as "停止 did nothing" — which is the complaint this answers, and
    the reason it is written here rather than left to the unwinding thread.
    ``finish_run`` overwrites it with the real verdict when that thread arrives.
    """
    opened = list(execution_state['open_records'])
    if not opened:
        return
    try:
        store = get_run_store()
    except Exception as e:
        add_log(t('run.recordWriteFailed', rid=' + '.join(opened), err=e))
        return
    for rid in opened:
        try:
            store.mark_stopping(rid)
        except Exception as e:
            add_log(t('run.recordWriteFailed', rid=rid, err=e))


def settle_orphaned_records() -> int:
    """Settle a record this process opened and then abandoned without a verdict.

    ``promote_stale_runs`` only ever ran at startup, so a row whose write failed (a
    locked runs.db at exactly the wrong moment) or whose daemon thread died with the
    window stayed on 运行中 until the service was restarted. Measured: that restart was
    faster than 停止, which is how this gap was found.

    Two things keep it safe to ask the question of a live server. It is asked under
    ``execute_lock`` — the same lock that claims a run — so it cannot settle a row a
    run an instant older has just opened; and it is limited to ``owned_records``, the
    ids THIS process wrote, so a second instance's live run is none of its business.
    """
    thread = execution_state.get('thread')
    if execution_state['running'] or (thread is not None and thread.is_alive()):
        return 0
    owned = set(execution_state.get('owned_records') or set())
    if not owned:
        return 0
    with execute_lock:
        # Re-read inside the lock: a claim that started while we were deciding has
        # now either finished or cannot proceed.
        thread = execution_state.get('thread')
        if execution_state['running'] or (thread is not None and thread.is_alive()):
            return 0
        owners = execution_state.get('record_owners') or {}
        groups: dict = {}
        for rid in owned:
            # A record opened by another account lives in THAT account's runs.db. Opening
            # this request's store could not see it and never repaired it.
            groups.setdefault(owners.get(rid), set()).add(rid)
        promoted = []
        for owner, ids in groups.items():
            state = owner_state(owner)
            if state is False:
                # The account is gone (deleted/disabled). Drop its ids instead of opening a
                # store that would mint an ownerless tree; nothing is left to settle.
                with _completed_lock:
                    execution_state['owned_records'].difference_update(ids)
                    for rid in ids:
                        execution_state.get('record_owners', {}).pop(rid, None)
                continue
            if state is None:
                # The registry could not be read. These ids are NOT known to be orphaned by a
                # deletion — keep them so a later settle (or the next page load) retries. The old
                # conservative verdict dropped them here, leaving a run stuck at 运行中 forever.
                continue
            try:
                with account_context.use(owner):
                    promoted.extend(
                        get_run_store().promote_stale_runs(
                            only=ids,
                            note=t('run.interrupted_by_dead_worker'),
                        )
                    )
            except Exception:
                # A store we cannot open is a store we cannot settle; the panel says so
                # through its own error, and 运行中 is not a lie worse than no answer.
                continue
            # A settled record needs no repeat visit on every later page load.
            with _completed_lock:
                execution_state['owned_records'].difference_update(ids)
                for rid in ids:
                    execution_state.get('record_owners', {}).pop(rid, None)
    if promoted:
        # Said out loud because it otherwise looks like the panel decided to lie: a
        # row flips to 已中断 with no run having ended in front of the user.
        add_log(t('run.reconciled', n=len(promoted)))
    return len(promoted)


def reject_live_run(run_id: str) -> bool:
    """True when run_id names a run a live thread is still writing.

    Discarding or deleting it mid-flight would pull the rows and cursor out
    from under the writer — the UI's 丢弃/删除 must go through Stop first.

    "Go through Stop" is not the same as "Stop has been honoured": after 停止 the
    worker is still settling, still holding its browsers, and still writing rows, so
    the answer must be yes until its thread is actually gone. Reading only
    ``running`` refused the live run before the Stop and allowed it during the one
    window where deleting it is most destructive.
    """
    if not run_id:
        return False
    return str(run_id) in live_run_ids()


def locked_run_ids() -> set[str]:
    """Run ids the user pinned (置顶). Retention — automatic *or* manual — must spare
    them, exactly as 清空/删除 already do; otherwise a lock silently dies to age."""
    return {str(key) for key in (lock_store.all_locks().get('runs') or [])}


def prune_orphan_run_locks() -> None:
    """Forget 置顶 keys whose run row no longer exists. A record can be removed by a
    path that did not drop its lock; without this, locks.json accumulates dead ids."""
    with contextlib.suppress(Exception):
        existing = get_run_store().run_ids()
        for key in locked_run_ids():
            if key not in existing:
                lock_store.drop('runs', key)


def as_run_ids(value) -> list[str]:
    """One id or a sequence of them, as a list of non-empty strings.

    A serial pass closes one record per workflow, so every "spare these" parameter in this
    domain takes either shape; normalising it in one place is what keeps 继续 from protecting
    only the record the request thread happens to hold."""
    if isinstance(value, str):
        return [value] if value else []
    return [str(v) for v in (value or []) if str(v)]


def housekeep_every_account() -> None:
    """Apply retention to every account's own ledger — the startup sweep in accounts mode.

    Only a scope that already holds something needs the sweep: opening a store for every account
    would CREATE an empty ``runs.db`` per account (the stores are lazy on purpose) and hold each
    handle open until shutdown. An open project moves both the run ledger and the dataset library
    out of the account tree, so the project's files count too.
    """
    from runtime import paths, stores
    from runtime.account_context import Account

    from services.accounts.service import get_account_service

    for row in get_account_service().store.list_users():
        if row['status'] != 'active':
            continue
        user_paths = paths.for_user(row['user_id'])
        with account_context.use(Account(row['user_id'], row['username'], row['role'])):
            live = paths.active()
            wanted = (user_paths.runs_db, user_paths.datasets_db, live.runs_db, live.datasets_db)
            if not any(os.path.isfile(candidate) for candidate in wanted):
                continue
            try:
                housekeep(force=True)
            finally:
                stores.release_user(row['user_id'])


def housekeep(exclude_run_id='', force: bool = False):
    """Apply the retention settings, containing every failure.

    A cleanup problem must never be what makes a run look failed, so nothing
    here propagates. ``exclude_run_id`` protects the record the caller is still
    writing — dropping its rows mid-run would destroy live state. It takes a
    sequence too, because a serial multi-workflow run closes one record per
    workflow and all of them are the state that was just built. The automatic
    sweep also spares every 置顶 record (the user's directive: a pin that only
    stopped a manual delete but not the age-based sweep is not a pin)."""
    keep = as_run_ids(exclude_run_id) + sorted(locked_run_ids())
    with contextlib.suppress(Exception):
        if force:
            get_housekeeper().run_now(exclude_run_id=keep)
        else:
            get_housekeeper().maybe_run(exclude_run_id=keep)
        # The chart backend is never touched by the runs.db sweep (it keys on its own
        # id), so age its metric rows here — otherwise it grows forever and plots
        # trends for crawls whose data is long gone.
        history_service.purge_older_than(int(get_setting('run_keep_days')))
    prune_orphan_run_locks()


def close_run(ctx: dict, outcome: str):
    """Record how a run ended.

    Never raises: losing the record must never lose the run itself — the rows were
    already safely in the database, this says only whether they are complete.

    But it does not swallow the failure *silently* either. A row left on 运行中 is read
    back as "still crawling", the resume banner will not offer it, and the only repair
    was restarting the service — measured, and it is why pressing 停止 used to look
    slower than a restart. The console therefore says which record it could not close,
    and `/api/runs/list` settles it on the next panel read (see ``run.reconciled``).

    Serial mode with several workflows opens one record per workflow, and each is
    closed with its own verdict the moment its workflow's turn ends; what is left
    standing here is the record that was still executing when the run exited, and
    the single-record case, where the whole run shares one verdict.
    """
    # ``open_records`` is set as soon as a record is opened, so a run that closed
    # every workflow it started arrives here with an EMPTY list — which means
    # nothing to close, not "close the run's own id" (that row may not exist at
    # all after the split, and re-writing a verdict over a workflow that already
    # got its own would be the worse mistake).
    records = ctx.get('open_records')
    with _completed_lock:
        attempted = set(execution_state['attempted_nodes'])
    for run_id in records if records is not None else [ctx['run_id']]:
        # Two separate guards, not one: ``settle_nodes`` commits once per unfinished node and is
        # the likelier of the two to fail, and it used to take ``finish_run`` down with it — the
        # record then stayed at 运行中, the 继续 banner never appeared, and the console said
        # “记录写入失败” with a cause that pointed at the wrong call.
        try:
            ctx['store'].settle_nodes(run_id)
        except Exception as e:
            add_log(t('run.recordWriteFailed', rid=run_id, err=e))
        try:
            ctx['store'].finish_run(run_id, outcome, attempted=attempted)
        except Exception as e:
            add_log(t('run.recordWriteFailed', rid=run_id, err=e))
    if records is not None:
        records[:] = []
