/* The composer's `@` picker. The list is the server's own candidates; this file only draws them
 * and writes the picked row into the turn. Typing `@` at the end of the composer opens it, the way
 * the classic panel does, so the two panels share the muscle memory while both exist. */
import { useEffect, useRef, useState } from 'react'
import { useAui, useAuiState } from '@assistant-ui/react'
import { XIcon } from 'lucide-react'

import { json } from './api'
import { has, t } from './i18n'
import type { Reference } from './model'

type Candidate = { kind: string; id: string; label?: string; detail?: string }

function kindLabel(kind: string): string {
  const key = `ai.ref.${kind}`
  return has(key) ? t(key) : kind
}

export function ReferenceChips({
  rows,
  onRemove,
}: {
  rows: Reference[]
  onRemove: (kind: string, id: string) => void
}) {
  if (!rows.length) return null
  return (
    <div className="flex flex-wrap gap-1 px-1 pb-1">
      {rows.map((row) => (
        <span
          key={`${row.kind}:${row.id}`}
          className="border-border bg-card aui-enter-soft inline-flex max-w-full items-center gap-1 rounded-sm border px-2 py-0.5 text-[11px]"
        >
          <span className="text-muted-foreground shrink-0">{kindLabel(row.kind)}</span>
          <span className="truncate">{row.label || row.id}</span>
          <button
            type="button"
            className="aui-press text-muted-foreground hover:text-foreground -me-1 rounded-sm p-0.5"
            aria-label={t('ai.remove')}
            onClick={() => onRemove(row.kind, row.id)}
          >
            <XIcon className="size-3" />
          </button>
        </span>
      ))}
    </div>
  )
}

export function ReferencePicker({ onPick }: { onPick: (row: Reference) => void }) {
  const aui = useAui()
  const text = useAuiState((state) => state.composer.text)
  const [rows, setRows] = useState<Candidate[]>([])
  const [open, setOpen] = useState(false)
  const [index, setIndex] = useState(0)
  const timer = useRef<number | null>(null)
  const menu = useRef<HTMLDivElement | null>(null)
  const activeRow = useRef<HTMLButtonElement | null>(null)
  //: One answer per query: a slow response for an older `@` must not overwrite the newer one.
  const seq = useRef(0)

  const match = /(?:^|[\s(])@([^\s@]{0,60})$/.exec(text)

  useEffect(() => {
    if (timer.current) window.clearTimeout(timer.current)
    if (!match) {
      seq.current += 1
      setOpen(false)
      setRows([])
      return
    }
    const query = match[1]
    const mine = ++seq.current
    timer.current = window.setTimeout(() => {
      void json<{ references?: Candidate[] }>(`/references?q=${encodeURIComponent(query)}`)
        .then((payload) => {
          if (mine !== seq.current) return
          setRows(payload.references || [])
          setIndex(0)
          setOpen(true)
        })
        .catch(() => {
          if (mine === seq.current) setOpen(false)
        })
    }, 140)
    return () => {
      if (timer.current) window.clearTimeout(timer.current)
    }
    // `match` is derived from `text`; keying the effect on the string is what avoids a fetch per render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text])

  const pick = (row: Candidate | undefined) => {
    if (!row) return
    const next = text.replace(/@[^\s@]{0,60}$/, '').replace(/\s+$/, '')
    aui.composer.setText(next ? `${next} ` : '')
    onPick({ kind: row.kind, id: row.id, label: row.label })
    setOpen(false)
  }

  useEffect(() => {
    if (!open) return
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null
      if (!target?.classList?.contains('aui-composer-input')) return
      if (event.key === 'Escape') {
        event.preventDefault()
        setOpen(false)
        return
      }
      if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        if (!rows.length) return
        event.preventDefault()
        const step = event.key === 'ArrowDown' ? 1 : -1
        setIndex((current) => (current + step + rows.length) % rows.length)
        return
      }
      if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
        if (!rows.length) return
        event.preventDefault()
        event.stopPropagation()
        pick(rows[index])
      }
    }
    const onPress = (event: PointerEvent) => {
      if (menu.current?.contains(event.target as Node)) return
      setOpen(false)
    }
    document.addEventListener('keydown', onKey, true)
    document.addEventListener('pointerdown', onPress, true)
    return () => {
      document.removeEventListener('keydown', onKey, true)
      document.removeEventListener('pointerdown', onPress, true)
    }
    // `pick` closes over the current text; the effect is re-created with it.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, rows, index, text])

  useEffect(() => {
    if (open) activeRow.current?.scrollIntoView?.({ block: 'nearest' })
  }, [open, index, rows])

  if (!open || !match) return null

  return (
    <div
      ref={menu}
      className="border-border bg-card aui-enter-soft absolute bottom-full start-0 z-40 mb-1 max-h-64 w-80 overflow-y-auto rounded-md border p-1 shadow-(--shadow)"
      role="listbox"
    >
      <div className="text-muted-foreground px-2 py-1 text-[11px]">{t('ai.refsTitle')}</div>
      {rows.length ? (
        rows.map((row, position) => (
          <button
            key={`${row.kind}:${row.id}`}
            ref={position === index ? activeRow : undefined}
            type="button"
            role="option"
            aria-selected={position === index}
            className={
              'aui-press hover:bg-foreground/[0.06] flex w-full items-baseline gap-2 rounded px-2 py-1 text-start text-[12px] ' +
              (position === index ? 'bg-foreground/[0.06]' : '')
            }
            onClick={() => pick(row)}
          >
            <span className="text-muted-foreground shrink-0 text-[11px]">{kindLabel(row.kind)}</span>
            <span className="min-w-0 flex-1 truncate">{row.label || row.id}</span>
            {row.detail ? <span className="text-muted-foreground shrink-0 text-[11px]">{row.detail}</span> : null}
          </button>
        ))
      ) : (
        <div className="text-muted-foreground px-2 py-2 text-xs">{t('ai.refsEmpty')}</div>
      )}
    </div>
  )
}
