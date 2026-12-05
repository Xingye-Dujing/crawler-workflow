/* Run monitors: arm through the same `/monitors` route the artifact card uses, list them, and
 * surface the deliveries the server's matcher wrote. A delivery is just a fact; the turn is the
 * user's (or an opted-in auto-analysis) decision, never a server-side model call. */
import { useCallback, useEffect, useRef, useState } from 'react'
import { BellIcon, Loader2Icon, XIcon } from 'lucide-react'

import { json, post } from './api'
import { has, t } from './i18n'
import type { Session } from './useAiSession'

export type MonitorSpec = {
  events?: string[]
  statuses?: string[]
  outcomes?: string[]
  run_id?: string
  console_contains?: string
  note?: string
}

export type Monitor = {
  id: string
  conversation_id: string
  status: string
  spec: MonitorSpec
  auto_analyze: boolean
  created_at?: string
}

export type MonitorCatalog = { events: string[]; statuses: string[]; outcomes: string[] }

export type MonitorDelivery = {
  id: string
  monitor_id: string
  conversation_id: string
  event: string
  auto_analyze: boolean
  payload?: Record<string, unknown>
  created_at?: string
}

function list(value: string): string[] {
  return value
    .split(',')
    .map((part) => part.trim())
    .filter(Boolean)
}

export function deliveryPrompt(event: MonitorDelivery): string {
  const payload = event.payload || {}
  const failed = ['failed', 'partial', 'stopped'].includes(String(payload.outcome || payload.status || ''))
  const head = t('ai.monitor.promptHead')
  const tail = t(failed ? 'ai.monitor.promptFailure' : 'ai.monitor.promptAsk')
  return `${head}\n\n\`\`\`json\n${JSON.stringify(payload, null, 2)}\n\`\`\`\n\n${tail}`
}

export async function armMonitor(session: Session, spec: MonitorSpec, autoAnalyze: boolean): Promise<Monitor> {
  const conversation = await session.ensureConversation()
  const payload = await post<{ monitor: Monitor }>('/monitors', {
    conversation_id: conversation,
    spec,
    auto_analyze: autoAnalyze,
  })
  return payload.monitor
}

export function useMonitors(session: Session) {
  const [monitors, setMonitors] = useState<Monitor[]>([])
  const [events, setEvents] = useState<MonitorDelivery[]>([])
  const [catalog, setCatalog] = useState<MonitorCatalog | null>(null)
  const seen = useRef(new Set<string>())
  const active = useRef(session.activeId)
  const running = useRef(session.running)
  active.current = session.activeId
  running.current = session.running

  const refreshMonitors = useCallback(async () => {
    try {
      const payload = await json<{ monitors?: Monitor[] }>('/monitors')
      setMonitors(payload.monitors || [])
    } catch {
      // the panel keeps its last list; arming/disarming names its own failure
    }
  }, [])

  const refreshCatalog = useCallback(async () => {
    try {
      const payload = await json<{ catalog?: MonitorCatalog }>('/monitors/catalog')
      setCatalog(payload.catalog || null)
    } catch {
      setCatalog(null)
    }
  }, [])

  const refreshEvents = useCallback(async () => {
    try {
      const payload = await json<{ events?: MonitorDelivery[] }>('/monitors/events')
      const rows = payload.events || []
      setEvents(rows)
      return rows
    } catch {
      return []
    }
  }, [])

  const ack = useCallback(async (id: string) => {
    try {
      await post(`/monitors/events/${encodeURIComponent(id)}/ack`)
    } catch {
      // the row may already be acknowledged; the next poll is the truth
    }
    setEvents((previous) => previous.filter((row) => row.id !== id))
  }, [])

  const deliver = useCallback(
    async (event: MonitorDelivery) => {
      const target = event.conversation_id
      if (target && target !== active.current) await session.openConversation(target)
      const sent = await session.send(deliveryPrompt(event))
      if (sent) await ack(event.id)
      return sent
    },
    [ack, session],
  )

  const deliverRef = useRef(deliver)
  deliverRef.current = deliver

  const disarm = useCallback(async (id: string) => {
    try {
      await json(`/monitors/${encodeURIComponent(id)}`, { method: 'DELETE' }).catch(() => undefined)
    } finally {
      setMonitors((previous) => previous.filter((row) => row.id !== id))
    }
  }, [])

  const create = useCallback(async (spec: MonitorSpec, autoAnalyze: boolean) => {
    const monitor = await armMonitor(session, spec, autoAnalyze)
    setMonitors((previous) => [monitor, ...previous])
    return monitor
  }, [session])

  useEffect(() => {
    void refreshMonitors()
    void refreshCatalog()
    void refreshEvents()
  }, [refreshCatalog, refreshEvents, refreshMonitors])

  useEffect(() => {
    let cancelled = false
    const tick = async () => {
      const rows = await refreshEvents()
      if (cancelled) return
      for (const event of rows) {
        if (!event.auto_analyze || seen.current.has(event.id)) continue
        if (running.current) return
        if (event.conversation_id && event.conversation_id !== active.current) continue
        seen.current.add(event.id)
        await deliverRef.current(event)
        return
      }
    }
    void tick()
    const timer = window.setInterval(() => void tick(), 10000)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [refreshEvents])

  return { monitors, events, catalog, refreshMonitors, refreshEvents, ack, deliver, disarm, create }
}

type MonitorsController = ReturnType<typeof useMonitors>

export function MonitorsPanel({
  session,
  controller,
  onClose,
}: {
  session: Session
  controller: MonitorsController
  onClose: () => void
}) {
  const { monitors, events, catalog } = controller
  const [building, setBuilding] = useState(false)
  const [event, setEvent] = useState('')
  const [statuses, setStatuses] = useState('')
  const [outcomes, setOutcomes] = useState('')
  const [runId, setRunId] = useState('')
  const [consoleText, setConsoleText] = useState('')
  const [note, setNote] = useState('')
  const [auto, setAuto] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const eventsCatalog = catalog?.events || []
  const selectedEvent = event || eventsCatalog[0] || ''

  // A dialog closes on Escape and on the scrim, like every other overlay this product opens; the
  // card itself must keep the click it received (a select or a text selection is not a dismissal).
  useEffect(() => {
    const onKey = (keyEvent: KeyboardEvent) => {
      if (keyEvent.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])

  const submit = async () => {
    setBusy(true)
    setError('')
    try {
      await controller.create(
        {
          events: [selectedEvent].filter(Boolean),
          statuses: list(statuses),
          outcomes: list(outcomes),
          run_id: runId.trim(),
          console_contains: consoleText.trim(),
          note: note.trim(),
        },
        auto,
      )
      setBuilding(false)
      setStatuses('')
      setOutcomes('')
      setRunId('')
      setConsoleText('')
      setNote('')
      setAuto(false)
    } catch (failure) {
      setError((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      data-slot="monitors-panel"
      role="dialog"
      aria-modal="true"
      className="fixed inset-0 z-50 flex items-center justify-center bg-(--scrim)"
      onPointerDown={(pointerEvent) => {
        if (pointerEvent.target === pointerEvent.currentTarget) onClose()
      }}
    >
      <div className="border-border bg-card flex max-h-[85vh] w-[min(94vw,560px)] flex-col gap-3 overflow-y-auto rounded-lg border p-4 shadow-(--shadow)">
        <div className="flex items-center justify-between gap-2">
          <div className="inline-flex items-center gap-1.5 text-sm font-medium">
            <BellIcon className="size-4" strokeWidth={1.4} />
            {t('ai.monitor.heading')}
            {events.length ? <span className="text-muted-foreground text-xs">· {events.length}</span> : null}
          </div>
          <button
            type="button"
            className="hover:bg-foreground/[0.06] rounded-sm p-1"
            onClick={onClose}
            aria-label={t('ai.close')}
          >
            <XIcon className="size-4" />
          </button>
        </div>

        {events.length ? (
          <div className="flex flex-col gap-1">
            <div className="text-muted-foreground text-[11px]">{t('ai.monitor.pending')}</div>
            {events.map((delivery) => (
              <div
                key={delivery.id}
                className="border-border flex items-center gap-2 rounded-sm border px-2 py-1.5 text-xs"
              >
                <span className="min-w-0 flex-1 truncate">
                  {delivery.event}
                  {delivery.payload?.run_id ? ` · ${String(delivery.payload.run_id)}` : ''}
                  {delivery.payload?.status ? ` · ${String(delivery.payload.status)}` : ''}
                </span>
                {delivery.auto_analyze ? (
                  <span className="border-border text-muted-foreground rounded-sm border px-1 text-[10px]">
                    {t('ai.monitor.autoTag')}
                  </span>
                ) : null}
                <button
                  type="button"
                  className="border-border hover:bg-foreground/[0.06] rounded-sm border px-2 py-0.5"
                  onClick={() => void controller.deliver(delivery)}
                >
                  {t('ai.monitor.deliver')}
                </button>
              </div>
            ))}
          </div>
        ) : (
          <div className="text-muted-foreground text-xs">{t('ai.monitor.nonePending')}</div>
        )}

        <div className="flex items-center justify-between">
          <div className="text-muted-foreground text-[11px]">{t('ai.monitor.watchHeading')}</div>
          <button
            type="button"
            className="border-border hover:bg-foreground/[0.06] rounded-sm border px-2 py-1 text-[11px]"
            onClick={() => setBuilding((open) => !open)}
          >
            {t('ai.monitor.build.new')}
          </button>
        </div>

        {building ? (
          <div className="border-border flex flex-col gap-2 rounded-sm border p-2">
            <label className="flex flex-col gap-0.5 text-[11px]">
              <span className="text-muted-foreground">{t('ai.monitor.build.event')}</span>
              <select
                className="border-border bg-card rounded-sm border px-2 py-1 text-xs"
                value={selectedEvent}
                onChange={(change) => setEvent(change.target.value)}
              >
                {eventsCatalog.map((name) => (
                  <option key={name} value={name}>
                    {has(`ai.monitor.event.${name}`) ? t(`ai.monitor.event.${name}`) : name}
                  </option>
                ))}
              </select>
            </label>
            <div className="grid grid-cols-2 gap-2">
              <input
                className="border-border bg-card rounded-sm border px-2 py-1 text-xs"
                placeholder={t('ai.monitor.build.statuses')}
                value={statuses}
                onChange={(change) => setStatuses(change.target.value)}
              />
              <input
                className="border-border bg-card rounded-sm border px-2 py-1 text-xs"
                placeholder={t('ai.monitor.build.outcomes')}
                value={outcomes}
                onChange={(change) => setOutcomes(change.target.value)}
              />
            </div>
            <input
              className="border-border bg-card rounded-sm border px-2 py-1 text-xs"
              placeholder={t('ai.monitor.build.runId')}
              value={runId}
              onChange={(change) => setRunId(change.target.value)}
            />
            <input
              className="border-border bg-card rounded-sm border px-2 py-1 text-xs"
              placeholder={t('ai.monitor.build.console')}
              value={consoleText}
              onChange={(change) => setConsoleText(change.target.value)}
            />
            <input
              className="border-border bg-card rounded-sm border px-2 py-1 text-xs"
              placeholder={t('ai.monitor.build.note')}
              value={note}
              onChange={(change) => setNote(change.target.value)}
            />
            <label className="flex items-center gap-2 text-[11px]">
              <input type="checkbox" checked={auto} onChange={(change) => setAuto(change.target.checked)} />
              {t('ai.monitor.build.auto')}
            </label>
            {error ? <div className="text-destructive text-[11px]">{error}</div> : null}
            <div className="flex justify-end gap-2">
              <button
                type="button"
                className="border-border hover:bg-foreground/[0.06] rounded-sm border px-2 py-1 text-[11px]"
                onClick={() => setBuilding(false)}
              >
                {t('dialog.cancel')}
              </button>
              <button
                type="button"
                className="border-foreground bg-transparent hover:bg-foreground/[0.06] rounded-sm border px-2 py-1 text-[11px] disabled:opacity-40"
                disabled={busy || !selectedEvent}
                onClick={() => void submit()}
              >
                {busy ? <Loader2Icon className="size-3 animate-spin" /> : t('ai.monitor.build.create')}
              </button>
            </div>
          </div>
        ) : null}

        <div className="flex flex-col gap-1">
          {monitors.length ? (
            monitors.map((monitor) => (
              <div
                key={monitor.id}
                className="border-border flex items-center gap-2 rounded-sm border px-2 py-1.5 text-xs"
              >
                <span className="min-w-0 flex-1 truncate">
                  {(monitor.spec.events || []).join(', ') || t('ai.monitor.heading')}
                  {monitor.spec.run_id ? ` · ${monitor.spec.run_id}` : ''}
                </span>
                {monitor.auto_analyze ? (
                  <span className="border-border text-muted-foreground rounded-sm border px-1 text-[10px]">
                    {t('ai.monitor.autoTag')}
                  </span>
                ) : null}
                {monitor.conversation_id && monitor.conversation_id !== session.activeId ? (
                  <span className="text-muted-foreground shrink-0 text-[10px]">{t('ai.monitor.otherConversation')}</span>
                ) : null}
                <button
                  type="button"
                  className="border-border hover:bg-foreground/[0.06] rounded-sm border px-2 py-0.5"
                  onClick={() => void controller.disarm(monitor.id)}
                >
                  {t('ai.monitor.disarm')}
                </button>
              </div>
            ))
          ) : (
            <div className="text-muted-foreground text-xs">{t('ai.monitor.empty')}</div>
          )}
        </div>
      </div>
    </div>
  )
}
