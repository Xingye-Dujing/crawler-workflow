/* Archived conversations are not in the sidebar's list, so without this panel a reader who archived
 * one could never see, restore or delete it again: PATCH archived=false and DELETE already exist on
 * the server, this is the missing door. */
import { useCallback, useState } from 'react'
import { ArchiveIcon, Loader2Icon, RotateCcwIcon, TrashIcon } from 'lucide-react'

import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { del, json } from './api'
import { confirmAction } from './host'
import type { Conversation } from './model'
import { useSession } from './session-context'
import { t } from '@/i18n'

export function ArchivedSessions() {
  const session = useSession()
  const [open, setOpen] = useState(false)
  const [rows, setRows] = useState<Conversation[]>([])
  const [loading, setLoading] = useState(false)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const payload = await json<{ conversations?: Conversation[] }>('/conversations?archived=1&limit=200')
      setRows(payload.conversations || [])
    } catch (failure) {
      setError((failure as Error).message)
    } finally {
      setLoading(false)
    }
  }, [])

  const show = () => {
    setOpen(true)
    void load()
  }

  const restore = async (id: string) => {
    setBusy(id)
    setError('')
    try {
      await json(`/conversations/${encodeURIComponent(id)}`, {
        method: 'PATCH',
        body: JSON.stringify({ archived: false }),
      })
      setRows((previous) => previous.filter((row) => row.id !== id))
      await session.refreshConversations()
    } catch (failure) {
      setError((failure as Error).message)
    } finally {
      setBusy('')
    }
  }

  const remove = async (id: string) => {
    // Deleting is irreversible and removes the transcript; the page's one dialog shell answers.
    if (!(await confirmAction(t('ai.confirmDeleteConversation')))) return
    setBusy(id)
    setError('')
    try {
      await del(`/conversations/${encodeURIComponent(id)}`)
      setRows((previous) => previous.filter((row) => row.id !== id))
      if (session.activeId === id) session.newChat()
      await session.refreshConversations()
    } catch (failure) {
      setError((failure as Error).message)
    } finally {
      setBusy('')
    }
  }

  return (
    <>
      <button
        type="button"
        data-slot="ai-archived-sessions"
        className="text-muted-foreground hover:text-foreground hover:bg-muted mt-auto flex h-8 shrink-0 items-center gap-2 rounded-md px-2.5 text-sm"
        onClick={show}
      >
        <ArchiveIcon className="size-4 shrink-0" />
        <span className="truncate">{t('ai.archivedSessions')}</span>
      </button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent data-panel="archived-sessions-panel" className="flex max-h-[80vh] w-[min(94vw,520px)] flex-col gap-3 sm:max-w-none">
          <DialogHeader>
            <DialogTitle>{t('ai.archivedSessions')}</DialogTitle>
            <DialogDescription>{t('ai.archivedHint')}</DialogDescription>
          </DialogHeader>
          {error ? <p className="text-destructive text-xs">{error}</p> : null}
          {loading ? (
            <div className="text-muted-foreground flex items-center gap-2 py-4 text-sm">
              <Loader2Icon className="size-4 animate-spin motion-reduce:animate-none" />
              {t('ai.loading')}
            </div>
          ) : rows.length ? (
            <div className="flex min-h-0 flex-col gap-1 overflow-y-auto">
              {rows.map((row) => (
                <div
                  key={row.id}
                  data-slot="archived-session-row"
                  className="hover:bg-muted flex items-center gap-2 rounded-md px-2 py-1.5"
                >
                  <span className="min-w-0 flex-1 truncate text-sm" title={row.title || ''}>
                    {row.title || t('ai.noConversation')}
                  </span>
                  <button
                    type="button"
                    className="text-muted-foreground hover:text-foreground hover:bg-foreground/[0.06] rounded-md p-1"
                    aria-label={t('ai.restore')}
                    title={t('ai.restore')}
                    disabled={busy === row.id}
                    onClick={() => void restore(row.id)}
                  >
                    <RotateCcwIcon className="size-4" />
                  </button>
                  <button
                    type="button"
                    className="text-muted-foreground hover:text-destructive hover:bg-destructive/10 rounded-md p-1"
                    aria-label={t('ai.delete')}
                    title={t('ai.delete')}
                    disabled={busy === row.id}
                    onClick={() => void remove(row.id)}
                  >
                    {busy === row.id ? (
                      <Loader2Icon className="size-4 animate-spin motion-reduce:animate-none" />
                    ) : (
                      <TrashIcon className="size-4" />
                    )}
                  </button>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-muted-foreground py-4 text-sm">{t('ai.noArchivedSessions')}</p>
          )}
        </DialogContent>
      </Dialog>
    </>
  )
}
