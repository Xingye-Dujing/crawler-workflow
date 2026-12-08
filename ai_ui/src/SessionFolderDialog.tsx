/* One folder browser for every place the AI panel binds a working folder: the workspace panel
 * (the open conversation, or the default root when there is none) and a sidebar row's
 * “move to folder”.
 *
 * The listing is the server's: the browser never guesses a path, and the roots come from the
 * machine table behind /workspace/browse. The shell is the page's one dialog, so focus, Escape
 * and the scrim are not a second implementation.
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import { FolderIcon, Loader2Icon } from 'lucide-react'

import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { json, post } from './api'
import { t } from './i18n'
import type { Conversation } from './model'
import type { WorkspaceState } from './useAiSession'

type Entry = { name: string; path: string; dir?: boolean }
/** `folder` is the walk's start folder, as the server resolved it. */
type Browse = { path?: string; parent?: string; entries?: Entry[]; roots?: Entry[]; folder?: string }

export type FolderSaved = { workspace?: WorkspaceState; conversation?: Conversation }

const smallButton = 'border-border text-muted-foreground hover:text-foreground rounded-sm border px-2 py-1 text-[11px] disabled:opacity-40'

export function SessionFolderDialog({
  open,
  conversationId = '',
  title,
  description,
  onClose,
  onSaved,
}: {
  open: boolean
  /** Browse and bind this conversation; '' edits the account's default root instead. */
  conversationId?: string
  title?: string
  description?: string
  onClose: () => void
  onSaved?: (saved: FolderSaved) => void
}) {
  const [browse, setBrowse] = useState<Browse | null>(null)
  const [current, setCurrent] = useState<WorkspaceState | null>(null)
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(false)
  const [picking, setPicking] = useState(false)
  //: Every listing request takes a ticket; an answer for an older ticket must not repaint
  //: the dialog after the reader moved to another folder or conversation.
  const ticketRef = useRef(0)

  const browseAt = useCallback(
    async (path: string, ticket: number) => {
      // Naming the conversation lets the server start the walk at that chat's own folder: the
      // browser is never told where the folder is, only what it is called.
      const query = conversationId ? `&conversation_id=${encodeURIComponent(conversationId)}` : ''
      try {
        const answer = await json<Browse>(`/workspace/browse?path=${encodeURIComponent(path || '')}${query}`)
        if (ticket !== ticketRef.current) return null
        setBrowse(answer)
        return answer
      } catch (failure) {
        if (ticket === ticketRef.current) {
          setStatus(t('ai.workspace.failed', { detail: (failure as Error).message }))
        }
        return null
      }
    },
    [conversationId],
  )

  useEffect(() => {
    if (!open) return
    const ticket = ++ticketRef.current
    setStatus('')
    setBrowse(null)
    setCurrent(null)
    setBusy(false)
    setPicking(false)
    setLoading(true)
    void (async () => {
      let state: WorkspaceState | null = null
      try {
        const query = conversationId ? `?conversation_id=${encodeURIComponent(conversationId)}` : ''
        state = (await json<{ workspace?: WorkspaceState }>(`/workspace${query}`)).workspace ?? null
      } catch (failure) {
        if (ticket === ticketRef.current) setStatus((failure as Error).message)
      }
      if (ticket !== ticketRef.current) return
      setCurrent(state)
      // A folder that vanished from disk is not a reason to show nothing: start at the account
      // root and let the reader pick another one. A conversation's own folder is known to the
      // server, so an empty path means "start where this chat already is".
      const start = state?.folder && state.exists !== false ? state.folder : ''
      const answer = await browseAt(start, ticket)
      if (!answer && start) await browseAt('', ticket)
      if (ticket === ticketRef.current) setLoading(false)
    })()
    // Closing or switching the conversation makes any listing still in flight stale.
    return () => {
      ticketRef.current += 1
    }
  }, [browseAt, conversationId, open])

  const go = async (path: string) => {
    const ticket = ++ticketRef.current
    setStatus('')
    setLoading(true)
    await browseAt(path, ticket)
    if (ticket === ticketRef.current) setLoading(false)
  }

  const pickNative = async () => {
    if (picking) return
    setPicking(true)
    setStatus(t('ai.workspace.pickWaiting'))
    try {
      const picked = await post<{ path?: string; cancelled?: boolean }>('/workspace/pick', {
        start: browse?.path || '',
      })
      if (picked.cancelled || !picked.path) {
        setStatus('')
        return
      }
      await go(picked.path)
    } catch (failure) {
      setStatus(t('ai.workspace.failed', { detail: (failure as Error).message }))
    } finally {
      setPicking(false)
    }
  }

  const save = async (path: string) => {
    if (busy) return
    setBusy(true)
    setStatus('')
    try {
      const target = conversationId
        ? `/conversations/${encodeURIComponent(conversationId)}/workspace`
        : '/workspace'
      const payload = await post<FolderSaved>(target, { path })
      onSaved?.(payload)
      onClose()
    } catch (failure) {
      setStatus(t('ai.workspace.failed', { detail: (failure as Error).message }))
    } finally {
      setBusy(false)
    }
  }

  const chosen = String(browse?.path || '')
  //: The bound folder as the server resolved it for this chat (the walk starts there). Compared
  //: against the browsed path so "use this folder" stays disabled until it actually changes.
  const bound = String(browse?.folder || current?.folder || '')
  const unchanged = Boolean(current?.configured) && Boolean(bound) && chosen === bound
  const directories = (browse?.entries || []).filter((entry) => entry.dir)
  const currentName = current?.workspace_kind === 'auto'
    ? t('ai.workspace.ownFolder')
    : current?.folder_name || current?.label || '—'

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next && !busy) onClose()
      }}
    >
      <DialogContent
        data-panel="session-folder"
        className="flex max-h-[80vh] w-[min(94vw,520px)] flex-col gap-2 sm:max-w-none"
      >
        <DialogHeader>
          <DialogTitle>{title || t('ai.workspace.title')}</DialogTitle>
          <DialogDescription>{description || t('ai.workspace.hint')}</DialogDescription>
        </DialogHeader>
        <div className="text-muted-foreground flex items-center gap-2 text-[11px]">
          <FolderIcon className="size-3.5 shrink-0" strokeWidth={1.4} />
          <span className="min-w-0 flex-1 truncate" title={bound}>
            {t('ai.sessionGroups.current', { name: currentName })}
          </span>
        </div>
        {current?.configured && current.exists === false ? (
          <p className="text-destructive text-[11px]">{t('ai.workspace.folderMissing')}</p>
        ) : null}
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
                onClick={() => void go(root.path)}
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
          {loading ? (
            <p className="text-muted-foreground flex items-center gap-2 p-2 text-[11px]">
              <Loader2Icon className="size-3 animate-spin motion-reduce:animate-none" />
              {t('ai.loading')}
            </p>
          ) : directories.length ? (
            directories.map((entry) => (
              <button
                key={entry.path}
                type="button"
                className="hover:bg-foreground/[0.06] flex w-full items-center gap-1 rounded-sm px-2 py-1 text-start text-[12px]"
                onClick={() => void go(entry.path)}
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
            <button type="button" className={smallButton} onClick={() => void go(String(browse.parent))}>
              {t('ai.workspace.up')}
            </button>
          ) : null}
          <button type="button" className={smallButton} disabled={picking} onClick={() => void pickNative()}>
            {t('ai.workspace.native')}
          </button>
          {current?.configured ? (
            <button type="button" className={smallButton} disabled={busy} onClick={() => void save('')}>
              {t('ai.sessionGroups.clear')}
            </button>
          ) : null}
          <button
            type="button"
            className="border-foreground text-foreground hover:bg-foreground/[0.06] inline-flex items-center gap-1 rounded-sm border px-2 py-1 text-[11px] disabled:opacity-40"
            disabled={busy || loading || picking || !chosen || unchanged}
            onClick={() => void save(chosen)}
          >
            {busy ? <Loader2Icon className="size-3 animate-spin motion-reduce:animate-none" /> : null}
            {t('ai.workspace.use')}
          </button>
          <button type="button" className={smallButton + ' ms-auto'} disabled={busy} onClick={onClose}>
            {t('ai.workspace.close')}
          </button>
        </div>
        {status ? <p className="text-destructive text-[11px]">{status}</p> : null}
      </DialogContent>
    </Dialog>
  )
}
