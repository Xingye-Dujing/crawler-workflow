/* The user's knowledge base: collections, entries, an editor, and a tab over the memories.
 *
 * Every call goes through the panel action door, so a disabled Knowledge panel withdraws the same
 * capability from the assistant. The memory tab is the AI store's own surface (short facts), shown
 * here because the standalone Memory panel was merged into this one; its storage is not shared. */
import { useCallback, useEffect, useState } from 'react'
import { PlusIcon, SearchIcon, TrashIcon } from 'lucide-react'

import { productJson } from '../../api'
import { OmmSelect } from '../../components/OmmSelect'
import { t } from '../../i18n'
import { callPanel } from '../../shell/actions'
import type { PanelProps } from '../../shell/types'
import { StudioSection } from '../studio/sections'

type Collection = { id: string; name: string; entry_count?: number }
type Row = { id: string; title: string; collection_id: string; tags: string; project: string; updated_at: string }
type Entry = Row & {
  body_md: string
  source_kind: string
  source_id: string
  links: { kind: string; ref_id: string; label: string }[]
  attachments: { source_kind: string; source_id: string; name: string; size: number }[]
}
type ExportFile = { name: string; handle?: string; group: string }

const input =
  'border-border bg-background w-full rounded-sm border px-2 py-1 text-[12px] outline-none focus:border-foreground/40'
const small = 'border-border text-muted-foreground hover:text-foreground rounded-sm border px-2 py-1 text-[11px]'

export default function KnowledgePanel({ session }: PanelProps) {
  const [tab, setTab] = useState<'base' | 'memory'>('base')
  const [collections, setCollections] = useState<Collection[]>([])
  const [rows, setRows] = useState<Row[]>([])
  const [collection, setCollection] = useState('')
  const [query, setQuery] = useState('')
  const [entry, setEntry] = useState<Entry | null>(null)
  const [draft, setDraft] = useState({ title: '', body: '', tags: '' })
  const [files, setFiles] = useState<ExportFile[]>([])
  const [handle, setHandle] = useState('')
  const [status, setStatus] = useState('')
  const [error, setError] = useState('')
  const [deleting, setDeleting] = useState(false)

  const load = useCallback(async () => {
    const answer = await callPanel<{ collections: Collection[]; entries: Row[] }>('knowledge', 'knowledge.list', {
      collection_id: collection,
      limit: 100,
    })
    setCollections(answer.collections || [])
    setRows(answer.entries || [])
  }, [collection])

  useEffect(() => {
    setError('')
    void load().catch((failure) => setError((failure as Error).message))
  }, [load])

  useEffect(() => {
    void productJson<{ groups?: { id: string; files: { name: string; handle?: string }[] }[] }>('/api/exports/tree')
      .then((tree) =>
        setFiles(
          (tree.groups || []).flatMap((group) =>
            group.files.map((file) => ({ name: file.name, handle: file.handle, group: group.id })),
          ),
        ),
      )
      .catch(() => setFiles([]))
  }, [])

  const open = async (id: string) => {
    setError('')
    try {
      const found = await callPanel<Entry>('knowledge', 'knowledge.read', { entry_id: id })
      setEntry(found)
      setDraft({ title: found.title, body: found.body_md || '', tags: found.tags || '' })
      setDeleting(false)
    } catch (failure) {
      setError((failure as Error).message)
    }
  }

  const startNew = () => {
    setEntry(null)
    setDraft({ title: '', body: '', tags: '' })
    setDeleting(false)
    setStatus('')
  }

  const search = async () => {
    if (!query.trim()) {
      await load()
      return
    }
    setError('')
    try {
      const answer = await callPanel<{ results: Row[] }>('knowledge', 'knowledge.search', { query })
      setRows(answer.results || [])
    } catch (failure) {
      setError((failure as Error).message)
    }
  }

  const save = async () => {
    setError('')
    try {
      const saved = await callPanel<Entry>('knowledge', 'knowledge.write', {
        entry_id: entry?.id || '',
        title: draft.title,
        body_md: draft.body,
        tags: draft.tags,
        collection_id: entry?.collection_id || collection || 'inbox',
      })
      setEntry(saved)
      setDraft({ title: saved.title, body: saved.body_md || '', tags: saved.tags || '' })
      setStatus(t('panel.knowledge.saved'))
      await load()
    } catch (failure) {
      setError((failure as Error).message)
    }
  }

  const remove = async () => {
    if (!entry) return
    setError('')
    try {
      await callPanel('knowledge', 'knowledge.delete', { entry_id: entry.id }, true)
      setDeleting(false)
      startNew()
      await load()
    } catch (failure) {
      setError((failure as Error).message)
    }
  }

  const importFile = async () => {
    if (!handle) return
    setError('')
    try {
      const answer = await callPanel<{ title: string; truncated: boolean }>('knowledge', 'knowledge.import', {
        handle,
      })
      setStatus(t('panel.knowledge.imported', { name: answer.title }) + (answer.truncated ? ' · …' : ''))
      await load()
    } catch (failure) {
      setError((failure as Error).message)
    }
  }

  return (
    <div data-slot="panel-knowledge" className="flex h-full min-h-0 flex-col">
      <div className="border-border flex shrink-0 items-center gap-1 border-b px-2 py-1.5">
        {(['base', 'memory'] as const).map((value) => (
          <button
            key={value}
            type="button"
            className={
              'rounded-sm px-2 py-1 text-[12px] ' +
              (tab === value ? 'bg-foreground/[0.06] text-foreground' : 'text-muted-foreground hover:text-foreground')
            }
            aria-pressed={tab === value}
            onClick={() => setTab(value)}
          >
            {t(value === 'base' ? 'panel.knowledge.tabBase' : 'panel.knowledge.tabMemory')}
          </button>
        ))}
      </div>

      {/* Both tabs stay mounted: a half-written memory must survive a look at the base, exactly
          like an editor panel survives a panel switch. The hidden one is display:none. */}
      <div
        hidden={tab !== 'memory'}
        aria-hidden={tab !== 'memory'}
        className="min-h-0 flex-1 overflow-y-auto p-2"
      >
        <p className="text-muted-foreground px-1 pb-2 text-[11px]">{t('panel.knowledge.memoryHint')}</p>
        <StudioSection session={session} section="memory" params={{}} />
      </div>
      <div hidden={tab !== 'base'} aria-hidden={tab !== 'base'} className="flex min-h-0 flex-1">
          <aside className="border-border flex w-40 shrink-0 flex-col gap-1 overflow-y-auto border-e p-1.5">
            <span className="text-muted-foreground px-1 text-[10px] uppercase tracking-wide">
              {t('panel.knowledge.collections')}
            </span>
            <button
              type="button"
              className={
                'flex items-center justify-between rounded-sm px-2 py-1 text-start text-[12px] ' +
                (collection ? 'text-muted-foreground hover:bg-foreground/[0.06]' : 'bg-foreground/[0.06]')
              }
              onClick={() => setCollection('')}
            >
              <span className="truncate">{t('panel.todos.all')}</span>
            </button>
            {collections.map((row) => (
              <button
                key={row.id}
                type="button"
                className={
                  'flex items-center justify-between gap-1 rounded-sm px-2 py-1 text-start text-[12px] ' +
                  (collection === row.id ? 'bg-foreground/[0.06]' : 'text-muted-foreground hover:bg-foreground/[0.06]')
                }
                onClick={() => setCollection(row.id)}
              >
                <span className="truncate">{row.name}</span>
                <span className="shrink-0 text-[10px]">{row.entry_count || 0}</span>
              </button>
            ))}
          </aside>

          <section className="border-border flex w-56 shrink-0 flex-col border-e">
            <div className="border-border flex items-center gap-1 border-b p-1.5">
              <input
                className={input}
                placeholder={t('panel.knowledge.search')}
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === 'Enter') void search()
                }}
              />
              <button type="button" className={small} aria-label={t('panel.knowledge.search')} onClick={() => void search()}>
                <SearchIcon className="size-3" />
              </button>
              <button type="button" className={small} aria-label={t('panel.knowledge.new')} onClick={startNew}>
                <PlusIcon className="size-3" />
              </button>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto p-1">
              {rows.length === 0 ? (
                <p className="text-muted-foreground p-2 text-[11px]">{t('panel.knowledge.empty')}</p>
              ) : (
                rows.map((row) => (
                  <button
                    key={row.id}
                    type="button"
                    className={
                      'flex w-full flex-col gap-0.5 rounded-sm px-2 py-1 text-start ' +
                      (entry?.id === row.id ? 'bg-foreground/[0.06]' : 'hover:bg-foreground/[0.04]')
                    }
                    onClick={() => void open(row.id)}
                  >
                    <span className="w-full truncate text-[12px]">{row.title}</span>
                    {row.tags || row.project ? (
                      <span className="text-muted-foreground w-full truncate text-[10px]">
                        {[row.tags, row.project].filter(Boolean).join(' · ')}
                      </span>
                    ) : null}
                  </button>
                ))
              )}
            </div>
          </section>

          <section className="flex min-w-0 flex-1 flex-col gap-1.5 overflow-y-auto p-2">
            <input
              className={input}
              placeholder={t('panel.knowledge.title')}
              value={draft.title}
              onChange={(event) => setDraft({ ...draft, title: event.target.value })}
            />
            <input
              className={input}
              placeholder={t('panel.knowledge.tags')}
              value={draft.tags}
              onChange={(event) => setDraft({ ...draft, tags: event.target.value })}
            />
            <textarea
              className={input + ' min-h-40 flex-1 resize-y font-mono leading-5'}
              placeholder={t('panel.knowledge.body')}
              value={draft.body}
              onChange={(event) => setDraft({ ...draft, body: event.target.value })}
            />
            <div className="flex flex-wrap items-center gap-1.5">
              <button type="button" className={small} onClick={() => void save()}>
                {t('panel.knowledge.save')}
              </button>
              {entry ? (
                deleting ? (
                  <>
                    <span className="text-destructive text-[10px]">{t('panel.knowledge.confirmDelete')}</span>
                    <button type="button" className="text-destructive text-[10px] underline" onClick={() => void remove()}>
                      {t('panel.knowledge.delete')}
                    </button>
                    <button type="button" className="text-muted-foreground text-[10px]" onClick={() => setDeleting(false)}>
                      {t('panel.knowledge.cancel')}
                    </button>
                  </>
                ) : (
                  <button
                    type="button"
                    className="text-muted-foreground hover:text-destructive inline-flex items-center gap-1 text-[11px]"
                    onClick={() => setDeleting(true)}
                  >
                    <TrashIcon className="size-3" />
                    {t('panel.knowledge.delete')}
                  </button>
                )
              ) : null}
              <span className="text-muted-foreground ms-auto text-[10px]">{status}</span>
            </div>
            {entry?.links?.length || entry?.attachments?.length ? (
              <div className="text-muted-foreground flex flex-col gap-0.5 text-[10px]">
                {(entry?.links || []).map((link) => (
                  <span key={`${link.kind}:${link.ref_id}`}>
                    {link.kind} · {link.ref_id} {link.label}
                  </span>
                ))}
                {(entry?.attachments || []).map((item) => (
                  <span key={`${item.source_kind}:${item.source_id}`}>
                    {item.source_kind} · {item.name}
                  </span>
                ))}
              </div>
            ) : null}
            <div className="border-border mt-1 flex items-center gap-1 border-t pt-1.5">
              <OmmSelect
                className={input}
                label={t('panel.knowledge.import')}
                value={handle}
                options={[
                  { value: '', label: t('panel.knowledge.importPick') },
                  ...files
                    .filter((file) => file.handle)
                    .map((file) => ({
                      value: String(file.handle),
                      label: `${file.group}/${file.name}`,
                    })),
                ]}
                onChange={setHandle}
              />
              <button type="button" className={small} onClick={() => void importFile()}>
                {t('panel.knowledge.import')}
              </button>
            </div>
            {error ? <p className="text-destructive text-[11px]">{error}</p> : null}
          </section>
      </div>
    </div>
  )
}
