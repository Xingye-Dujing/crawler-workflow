"use client";

/* One keyboard-first door to the panel's actions and conversations (Cmd/Ctrl+K). It is a view over
 * the session the panel already owns: no second store, no second list. */

import { useEffect, useMemo, useRef, useState } from 'react'
import { CornerDownLeftIcon, HistoryIcon, PlusIcon, SearchIcon } from 'lucide-react'

import { t } from './i18n'
import { useSession } from './session-context'
import { registeredCommands } from './shell/contributions'
import { useContributions } from './shell/useContributions'

type Props = {
  open: boolean
  onClose: () => void
  /** A new chat is opened on the conversation panel, not left behind whatever panel is showing. */
  onNew: () => void
  /** Any action that starts or opens a turn lands on the conversation panel. */
  onChat: () => void
  onSessions: () => void
  onSettings: () => void
  onMonitors: () => void
  onStudio: () => void
}

type Action = { id: string; label: string; hint?: string; run: () => void }

export function CommandPalette({
  open,
  onClose,
  onNew,
  onChat,
  onSessions,
  onSettings,
  onMonitors,
  onStudio,
}: Props) {
  const session = useSession()
  const contributions = useContributions()
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const input = useRef<HTMLInputElement>(null)
  const activeRow = useRef<HTMLButtonElement>(null)

  const actions = useMemo<Action[]>(() => {
    const rows: Action[] = [
      { id: 'new', label: t('ai.newChat'), hint: '', run: onNew },
      { id: 'sessions', label: t('ai.sessions'), hint: '', run: onSessions },
      { id: 'studio', label: t('ai.studioTitle'), hint: '', run: onStudio },
      { id: 'settings', label: t('ai.settings'), hint: '', run: onSettings },
      { id: 'monitors', label: t('ai.monitor.heading'), hint: '', run: onMonitors },
      {
        id: 'compact',
        label: t('ai.compact'),
        hint: t('ai.compactHint'),
        run: () => {
          onChat()
          void session.send(t('ai.compactPrompt'), [], undefined, { references: [], quote: '', fromComposer: false })
        },
      },
      {
        id: 'summarize',
        label: t('ai.summarize'),
        hint: t('ai.summarizeHint'),
        run: () => {
          onChat()
          void session.send(t('ai.summarizePrompt'), [], undefined, { references: [], quote: '', fromComposer: false })
        },
      },
    ]
    for (const row of session.conversations.slice(0, 20)) {
      rows.push({
        id: `c:${row.id}`,
        label: row.title || t('ai.noConversation'),
        hint: t('ai.sessions'),
        run: () => {
          onChat()
          void session.openConversation(row.id)
        },
      })
    }
    /* Client panels contribute commands; an id the shell already owns is skipped, so a
       contribution can add a command but never replace one. */
    const taken = new Set(rows.map((row) => row.id))
    for (const row of registeredCommands()) {
      if (taken.has(row.id)) continue
      taken.add(row.id)
      rows.push({ id: row.id, label: row.title, hint: row.hint || '', run: row.run })
    }
    return rows
  }, [contributions, onChat, onMonitors, onNew, onSessions, onSettings, onStudio, session])

  const filtered = useMemo(() => {
    const needle = query.trim().toLowerCase()
    if (!needle) return actions
    return actions.filter((row) => row.label.toLowerCase().includes(needle))
  }, [actions, query])

  useEffect(() => {
    if (!open) return undefined
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
    setQuery('')
    setActive(0)
    input.current?.focus()
    // Closing returns the keyboard to what opened the palette, not to <body>.
    return () => opener?.focus()
  }, [open])

  useEffect(() => setActive(0), [query])

  useEffect(() => {
    if (!open) return undefined
    // Escape belongs to the palette even after the pointer moved the focus onto a row. The input's
    // own handler still owns the first press; this one is for every other focus location.
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || event.defaultPrevented) return
      event.preventDefault()
      onClose()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [open, onClose])

  useEffect(() => {
    // Keyboard selection must stay visible: a list taller than the box used to move the highlight
    // below the fold with no scroll.
    activeRow.current?.scrollIntoView?.({ block: 'nearest' })
  }, [active])

  if (!open) return null
  const choose = (action: Action | undefined) => {
    if (!action) return
    action.run()
    onClose()
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-(--scrim) pt-[12vh]"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose()
      }}
    >
      <div
        data-slot="ai-command-palette"
        role="dialog"
        aria-modal="true"
        aria-label={t('ai.palette')}
        className="aui-enter-soft border-border bg-card flex w-[min(560px,92vw)] flex-col overflow-hidden rounded-xl border shadow-(--shadow)"
        onKeyDown={(event) => {
          if (event.key !== 'Tab') return
          const focusable = Array.from(
            event.currentTarget.querySelectorAll<HTMLElement>(
              'button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])',
            ),
          ).filter((element) => element.getClientRects().length > 0)
          if (!focusable.length) return
          const first = focusable[0]
          const last = focusable[focusable.length - 1]
          const active = document.activeElement
          if (event.shiftKey && (active === first || !event.currentTarget.contains(active))) {
            event.preventDefault()
            last.focus()
          } else if (!event.shiftKey && active === last) {
            event.preventDefault()
            first.focus()
          }
        }}
      >
        <div className="border-border flex items-center gap-2 border-b px-3 py-2.5">
          <SearchIcon className="text-muted-foreground size-4 shrink-0" />
          <input
            ref={input}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder={t('ai.palettePlaceholder')}
            aria-label={t('ai.palettePlaceholder')}
            className="placeholder:text-muted-foreground/60 min-w-0 flex-1 border-0 bg-transparent text-[13px] outline-none"
            onKeyDown={(event) => {
              if (event.key === 'Escape') {
                event.preventDefault()
                onClose()
              } else if (event.key === 'ArrowDown') {
                event.preventDefault()
                setActive((index) => Math.min(filtered.length - 1, index + 1))
              } else if (event.key === 'ArrowUp') {
                event.preventDefault()
                setActive((index) => Math.max(0, index - 1))
              } else if (event.key === 'Enter') {
                event.preventDefault()
                choose(filtered[active])
              }
            }}
          />
          <span className="text-muted-foreground font-mono text-[10px]">esc</span>
        </div>
        <div role="listbox" className="max-h-[52vh] overflow-y-auto p-1">
          {filtered.length ? (
            filtered.map((action, index) => (
              <button
                key={action.id}
                ref={index === active ? activeRow : undefined}
                type="button"
                role="option"
                aria-selected={index === active}
                data-active={index === active || undefined}
                className="hover:bg-foreground/[0.05] data-[active]:bg-foreground/[0.06] flex w-full items-center gap-2 rounded-md border-0 bg-transparent px-2.5 py-1.5 text-start text-[12.5px] outline-none"
                onMouseEnter={() => setActive(index)}
                onClick={() => choose(action)}
              >
                {action.id.startsWith('c:') ? (
                  <HistoryIcon className="text-muted-foreground size-3.5 shrink-0" />
                ) : action.id === 'new' ? (
                  <PlusIcon className="text-muted-foreground size-3.5 shrink-0" />
                ) : (
                  <CornerDownLeftIcon className="text-muted-foreground size-3.5 shrink-0" />
                )}
                <span className="min-w-0 flex-1 truncate">{action.label}</span>
                {action.hint ? (
                  <span className="text-muted-foreground shrink-0 font-mono text-[10px]">{action.hint}</span>
                ) : null}
              </button>
            ))
          ) : (
            <p className="text-muted-foreground px-2.5 py-3 text-[12px]">{t('ai.paletteEmpty')}</p>
          )}
        </div>
        <div className="border-border text-muted-foreground border-t px-3 py-1.5 font-mono text-[10px]">
          {t('ai.paletteHint')}
        </div>
      </div>
    </div>
  )
}
