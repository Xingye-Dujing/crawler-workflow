/* The island's shell: a rail of main panels, one active surface, an optional side surface, and the
 * dock controls. It reads the boot map for every list it draws — there is no second panel list. */
import { useEffect, useMemo, useState } from 'react'
import {
  BellIcon,
  CircleHelpIcon,
  HistoryIcon,
  Maximize2Icon,
  Minimize2Icon,
  PinIcon,
  PlusIcon,
  XIcon,
} from 'lucide-react'

import { productUrl } from '../api'
import { useShell } from '../DockFrame'
import { has, t } from '../i18n'
import { useMonitors } from '../Monitors'
import ChatPanel from '../panels/chat'
import { PanelOutlet } from './PanelOutlet'
import { PanelRail } from './PanelRail'
import { usePanelStore } from './store'
import type { PanelEntry } from './boot'
import type { PanelProps } from './types'

export function PanelShell({ session }: { session: PanelProps['session'] }) {
  const shell = useShell()
  const monitors = useMonitors(session)
  const { boot, active, side, params, panelParams, loading, error, load, refresh, open, toggleSide } =
    usePanelStore()

  /* A panel is a surface, not a modal: revisiting it must show the editor the reader left, not a
     fresh one. The shell therefore keeps every visited panel mounted and hides the rest, the same
     rule the chat already follows. Drafts stay in their own component state (no storage replay, so
     an old draft can never appear under another entry), and only the visible surface contributes
     commands, previews or tool cards. */
  const [visited, setVisited] = useState<string[]>([])

  useEffect(() => {
    if (active && active !== 'chat') {
      setVisited((previous) => (previous.includes(active) ? previous : [...previous, active]))
    }
  }, [active])

  useEffect(() => {
    // A pack that was disabled or removed takes its held panel (and its stale draft) with it.
    if (!boot) return
    setVisited((previous) =>
      previous.filter((id) => boot.entries.some((entry) => entry.id === id && entry.enabled)),
    )
  }, [boot])

  useEffect(() => {
    void load()
  }, [load])

  /* The map changes outside this page too (a pack installed by the assistant, a layout edit in
     another tab). The server's change stream says "refetch"; the map's rev decides if anything
     moved. A page without EventSource simply keeps the map it loaded. */
  useEffect(() => {
    if (typeof EventSource === 'undefined') return undefined
    const stream = new EventSource(productUrl('/api/panels/events'))
    const onChange = () => void refresh()
    stream.addEventListener('message', onChange)
    return () => {
      stream.removeEventListener('message', onChange)
      stream.close()
    }
  }, [refresh])

  const actions = useMemo(() => ({ open, toggleSide }), [open, toggleSide])

  if (loading) {
    return (
      <div className="text-muted-foreground flex h-full items-center justify-center text-[12px]">
        {t('panel.loading')}
      </div>
    )
  }
  if (!boot) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-2 p-6 text-center">
        <p className="text-[13px] font-medium">{t('ai.title')}</p>
        <p className="text-muted-foreground max-w-sm text-[12px]">{error}</p>
        <button
          type="button"
          className="border-border text-muted-foreground hover:text-foreground rounded-sm border px-2 py-1 text-[11px]"
          onClick={() => void load()}
        >
          {t('panel.retry')}
        </button>
      </div>
    )
  }

  const place = (entry: PanelEntry, host: string) => entry.placements.find((item) => item.host === host)
  const main = boot.entries.filter((entry) => entry.enabled && place(entry, 'island')?.region === 'main')
  const chat = boot.entries.find((entry) => entry.id === 'chat')
  const sessions = boot.entries.find((entry) => entry.id === 'sessions')
  const settings = boot.entries.find((entry) => entry.id === 'settings') || null
  const current = boot.entries.find((entry) => entry.id === active) || chat
  const aside = side ? boot.entries.find((entry) => entry.id === side) : undefined

  const provider = session.bootstrap?.providers?.find((row) => row.id === session.config.provider)
  const model = provider?.models?.find((row) => row.id === session.config.model)
  const runtimeRow = (session.bootstrap?.runtimes || []).find((row) => row.id === session.config.runtime)
  const runtimeLabel = session.config.runtime
    ? runtimeRow?.label_key && has(runtimeRow.label_key)
      ? t(runtimeRow.label_key)
      : has(`ai.runtime.${session.config.runtime}`)
        ? t(`ai.runtime.${session.config.runtime}`)
        : session.config.runtime
    : ''
  const modelLabel = session.config.runtime
    ? `${runtimeLabel}${session.config.model ? ` · ${session.config.model}` : ''}`
    : model?.label || model?.id || session.config.model || '—'
  const otherPending = session.otherPending?.[0]
  /* The active id joins the list on this very render, so the first visit never paints an empty
     frame while the effect above records it. */
  const heldPanels = visited.includes(active) || active === 'chat' ? visited : [...visited, active]

  return (
    <div className="cixi-ai-root flex h-full min-h-0 flex-col">
      <header className="border-border flex h-11 shrink-0 items-center gap-1.5 border-b px-2">
        <button
          type="button"
          className={
            'hover:bg-foreground/[0.06] rounded-md p-1.5 ' + (side === 'sessions' ? 'bg-foreground/[0.06]' : '')
          }
          aria-label={t('ai.sessions')}
          aria-pressed={side === 'sessions'}
          disabled={!sessions?.enabled}
          onClick={() => toggleSide('sessions')}
        >
          <HistoryIcon className="size-4" strokeWidth={1.4} />
        </button>
        {otherPending ? (
          <button
            type="button"
            className="hover:bg-foreground/[0.06] relative rounded-md p-1.5"
            aria-label={t('ai.questionTray')}
            title={otherPending.conversation_title || t('ai.questionTray')}
            onClick={() => {
              if (otherPending.conversation_id) void session.openConversation(otherPending.conversation_id)
              open('chat')
            }}
          >
            <CircleHelpIcon className="size-4" strokeWidth={1.4} />
            <span className="aui-badge bg-(--accent) text-background absolute -end-0.5 -top-0.5 min-w-3 rounded-full px-0.5 text-center text-[9px] leading-3">
              {session.otherPending.length}
            </span>
          </button>
        ) : null}
        <button
          type="button"
          className={
            'hover:bg-foreground/[0.06] relative rounded-md p-1.5 ' + (active === 'monitors' ? 'bg-foreground/[0.06]' : '')
          }
          aria-label={t('ai.monitor.heading')}
          aria-pressed={active === 'monitors'}
          onClick={() => open('monitors')}
        >
          <BellIcon className="size-4" strokeWidth={1.4} />
          {monitors.events.length ? (
            <span className="aui-badge bg-(--accent) text-background absolute -end-0.5 -top-0.5 min-w-3 rounded-full px-0.5 text-center text-[9px] leading-3">
              {monitors.events.length}
            </span>
          ) : null}
        </button>
        <div className="min-w-0 flex-1 truncate text-[13px] font-medium">
          {current ? current.title || t(current.title_key) : t('ai.title')}
        </div>
        <button
          type="button"
          className="text-muted-foreground hover:text-foreground border-border max-w-40 truncate rounded-md border px-2 py-1 text-xs"
          onClick={() => open('settings')}
        >
          {modelLabel}
        </button>
        <button
          type="button"
          className="hover:bg-foreground/[0.06] rounded-md p-1.5"
          aria-label={t('ai.newChat')}
          onClick={() => {
            session.newChat()
            open('chat')
          }}
        >
          <PlusIcon className="size-4" strokeWidth={1.4} />
        </button>
        {shell.mode === 'dock' ? (
          <>
            <button
              type="button"
              className={
                'hover:bg-foreground/[0.06] rounded-md p-1.5 ' + (shell.pinned ? 'bg-foreground/[0.06]' : '')
              }
              aria-label={t(shell.pinned ? 'ai.pinOn' : 'ai.pinOff')}
              aria-pressed={shell.pinned}
              onClick={shell.togglePin}
            >
              <PinIcon className="size-4" strokeWidth={1.4} />
            </button>
            <button
              type="button"
              className="hover:bg-foreground/[0.06] rounded-md p-1.5"
              aria-label={t('ai.fullscreen')}
              aria-pressed={shell.full}
              onClick={shell.toggleFull}
            >
              {shell.full ? (
                <Minimize2Icon className="size-4" strokeWidth={1.4} />
              ) : (
                <Maximize2Icon className="size-4" strokeWidth={1.4} />
              )}
            </button>
            <button
              type="button"
              className="hover:bg-foreground/[0.06] rounded-md p-1.5"
              aria-label={t('ai.close')}
              onClick={shell.close}
            >
              <XIcon className="size-4" strokeWidth={1.4} />
            </button>
          </>
        ) : null}
      </header>

      {boot.layout_error ? (
        <div className="border-border text-muted-foreground border-b px-3 py-1.5 text-[11px]">
          {t('panel.layout', { detail: boot.layout_error })}
        </div>
      ) : null}
      {error ? (
        <div className="border-destructive/40 bg-destructive/5 text-destructive border-b px-3 py-1.5 text-[11px]">
          {error}
        </div>
      ) : null}

      {session.error ? (
        <div className="border-destructive/40 bg-destructive/5 text-destructive aui-enter relative flex items-start gap-2 overflow-hidden border-b px-3 py-2 text-xs">
          <span aria-hidden className="aui-rule pointer-events-none absolute inset-y-0 start-0 w-0.5 bg-current opacity-60" />
          <span className="flex-1 whitespace-pre-wrap">{session.error}</span>
          <button type="button" className="aui-press" onClick={() => session.clearError()} aria-label={t('ai.close')}>
            <XIcon className="size-3.5" />
          </button>
        </div>
      ) : null}

      <div className="cixi-ai-body flex min-h-0 flex-1">
        <PanelRail entries={main} active={active} settings={settings} onOpen={(id) => open(id)} />
        {aside ? (
          <aside
            data-slot="ai-side"
            className="aui-slide-in border-border bg-card flex w-56 shrink-0 flex-col overflow-y-auto border-e p-2"
          >
            <PanelOutlet entry={aside} session={session} params={params} shell={actions} monitors={monitors} />
          </aside>
        ) : null}
        <main className="cixi-ai-thread relative min-w-0 flex-1">
          <div className={active === 'chat' ? 'h-full' : 'hidden'}>
            {chat ? (
              <ChatPanel entry={chat} session={session} params={params} shell={actions} monitors={monitors} />
            ) : null}
          </div>
          {heldPanels.map((id) => {
            const entry = boot.entries.find((item) => item.id === id)
            if (!entry || !entry.enabled) return null
            const shown = id === active
            return (
              <div
                key={id}
                hidden={!shown}
                aria-hidden={!shown}
                className={shown ? 'aui-fade-in absolute inset-0 overflow-y-auto' : undefined}
              >
                <PanelOutlet
                  entry={entry}
                  session={session}
                  params={shown ? params : panelParams[id] || {}}
                  shell={actions}
                  monitors={monitors}
                  visible={shown}
                />
              </div>
            )
          })}
        </main>
      </div>
    </div>
  )
}
