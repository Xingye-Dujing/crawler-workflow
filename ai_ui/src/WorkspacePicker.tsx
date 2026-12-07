/* The AI's working folder: the server's own directory listing, the other disks, and the desktop's
 * native picker. The browser never guesses a path — every root and child is the server's answer. */
import { useEffect, useRef, useState } from 'react'
import { FolderIcon } from 'lucide-react'

import { json, post } from './api'
import { t } from './i18n'
import type { Session } from './useAiSession'

type Entry = { name: string; path: string; dir?: boolean }
type Browse = { path?: string; parent?: string; entries?: Entry[]; roots?: Entry[] }

export function WorkspacePicker({ session }: { session: Session }) {
  const [browse, setBrowse] = useState<Browse | null>(null)
  const [open, setOpen] = useState(false)
  const [status, setStatus] = useState('')
  const overlayRef = useRef<HTMLDivElement>(null)
  const dialogRef = useRef<HTMLDivElement>(null)
  const opener = useRef<HTMLElement | null>(null)
  const workspace = session.bootstrap?.workspace || {}
  const cloud = Boolean(workspace.cloud)
  const name = String(workspace.folder_name || '')

  useEffect(() => {
    if (!open) {
      opener.current?.focus()
      return undefined
    }
    opener.current = document.activeElement instanceof HTMLElement ? document.activeElement : null
    const focusables = () =>
      Array.from(
        dialogRef.current?.querySelectorAll<HTMLElement>(
          'button:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])',
        ) || [],
      ).filter((element) => element.getClientRects().length > 0)
    focusables()[0]?.focus()
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        // Capture runs before the dock's bubble listener, so Escape closes this layer and does not
        // also drop the dock out of full screen.
        event.preventDefault()
        setOpen(false)
        return
      }
      if (event.key !== 'Tab') return
      const rows = focusables()
      if (!rows.length) return
      const first = rows[0]
      const last = rows[rows.length - 1]
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault()
        last.focus()
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault()
        first.focus()
      }
    }
    document.addEventListener('keydown', onKey, true)
    return () => document.removeEventListener('keydown', onKey, true)
  }, [open])

  if (cloud) return null

  const load = async (path: string) => {
    setStatus('')
    try {
      setBrowse(await json<Browse>(`/workspace/browse?path=${encodeURIComponent(path || '')}`))
    } catch (failure) {
      setStatus(t('ai.workspace.failed', { detail: (failure as Error).message }))
    }
  }

  const show = async () => {
    setOpen(true)
    await load(String(workspace.folder || ''))
  }

  const use = async (path: string) => {
    setStatus('')
    try {
      const payload = await post<{ workspace?: Record<string, unknown> }>('/workspace', { path: path || '' })
      if (payload.workspace) session.setWorkspace(payload.workspace)
      setOpen(false)
    } catch (failure) {
      setStatus(t('ai.workspace.failed', { detail: (failure as Error).message }))
    }
  }

  const pickNative = async () => {
    setStatus(t('ai.workspace.pickWaiting'))
    try {
      const payload = await post<{ path?: string; cancelled?: boolean }>('/workspace/pick', {
        start: browse?.path || '',
      })
      if (payload.cancelled || !payload.path) {
        setStatus('')
        return
      }
      await use(payload.path)
    } catch (failure) {
      setStatus(t('ai.workspace.failed', { detail: (failure as Error).message }))
    }
  }

  const directories = (browse?.entries || []).filter((entry) => entry.dir)

  return (
    <>
      <button
        type="button"
        data-slot="workspace-chip"
        className={
          'max-w-32 truncate rounded-sm border px-2 py-1 text-[11px] ' +
          (name
            ? 'border-border text-foreground'
            : 'border-border text-muted-foreground hover:text-foreground')
        }
        title={String(workspace.folder || t('ai.workspace.title'))}
        onClick={() => void show()}
      >
        {name || t('ai.workspace.choose')}
      </button>
      {open ? (
        <div
          ref={overlayRef}
          data-slot="workspace-dialog"
          role="dialog"
          aria-modal="true"
          aria-label={t('ai.workspace.title')}
          className="fixed inset-0 z-50 flex items-center justify-center bg-(--scrim)"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setOpen(false)
          }}
        >
          <div
            ref={dialogRef}
            className="border-border bg-card flex max-h-[80vh] w-[min(92vw,520px)] flex-col gap-2 rounded-lg border p-3 shadow-(--shadow)"
          >
            <div className="flex items-center gap-2">
              <FolderIcon className="text-muted-foreground size-4" strokeWidth={1.4} />
              <span className="flex-1 text-[13px] font-medium">{t('ai.workspace.title')}</span>
              <button
                type="button"
                className="hover:bg-foreground/[0.06] rounded-sm p-1"
                aria-label={t('ai.workspace.close')}
                onClick={() => setOpen(false)}
              >
                ×
              </button>
            </div>
            {(browse?.roots || []).length > 1 ? (
              <div className="flex flex-wrap gap-1">
                {(browse?.roots || []).map((root) => (
                  <button
                    key={root.path}
                    type="button"
                    className={
                      'rounded-sm border px-2 py-0.5 text-[11px] ' +
                      (root.path === browse?.path
                        ? 'border-foreground/40 text-foreground'
                        : 'border-border text-muted-foreground hover:text-foreground')
                    }
                    onClick={() => void load(root.path)}
                  >
                    {root.name}
                  </button>
                ))}
              </div>
            ) : null}
            <div className="text-muted-foreground truncate font-mono text-[10px]" title={browse?.path || ''}>
              {browse?.path || ''}
            </div>
            <div className="border-border min-h-24 flex-1 overflow-y-auto rounded-sm border p-1">
              {directories.length ? (
                directories.map((entry) => (
                  <button
                    key={entry.path}
                    type="button"
                    className="hover:bg-foreground/[0.06] flex w-full items-center gap-1 rounded-sm px-2 py-1 text-start text-[12px]"
                    onClick={() => void load(entry.path)}
                  >
                    <span className="text-muted-foreground">▸</span>
                    <span className="truncate">{entry.name}</span>
                  </button>
                ))
              ) : (
                <p className="text-muted-foreground p-2 text-[11px]">{t('ai.workspace.empty')}</p>
              )}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {browse?.parent ? (
                <button
                  type="button"
                  className="border-border text-muted-foreground hover:text-foreground rounded-sm border px-2 py-1 text-[11px]"
                  onClick={() => void load(String(browse.parent))}
                >
                  {t('ai.workspace.up')}
                </button>
              ) : null}
              <button
                type="button"
                className="border-border text-muted-foreground hover:text-foreground rounded-sm border px-2 py-1 text-[11px]"
                onClick={() => void pickNative()}
              >
                {t('ai.workspace.native')}
              </button>
              <button
                type="button"
                className="border-foreground text-foreground hover:bg-foreground/[0.06] rounded-sm border px-2 py-1 text-[11px]"
                onClick={() => void use(String(browse?.path || ''))}
              >
                {t('ai.workspace.use')}
              </button>
              {workspace.folder ? (
                <button
                  type="button"
                  className="border-border text-muted-foreground hover:text-foreground rounded-sm border px-2 py-1 text-[11px]"
                  onClick={() => void use('')}
                >
                  {t('ai.workspace.clear')}
                </button>
              ) : null}
              <button
                type="button"
                className="text-muted-foreground hover:text-foreground ms-auto rounded-sm px-2 py-1 text-[11px]"
                onClick={() => setOpen(false)}
              >
                {t('ai.workspace.close')}
              </button>
            </div>
            <p className="text-muted-foreground text-[11px]">{t('ai.workspace.hint')}</p>
            {status ? <p className="text-destructive text-[11px]">{status}</p> : null}
          </div>
        </div>
      ) : null}
    </>
  )
}
