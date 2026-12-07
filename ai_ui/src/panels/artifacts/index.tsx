/* Produced files: the run/manual export groups with their lineage, plus the conversation's artifact
 * proposals. A run file opens in the viewer through its signed handle; an AI proposal is applied
 * from its card in the conversation. */
import { useEffect, useMemo, useState } from 'react'

import { json, productJson } from '../../api'
import { has, t } from '../../i18n'
import { fileSize } from '../../shell/format'
import type { PanelProps } from '../../shell/types'

type FileRow = { name: string; size?: number; kind?: string; handle?: string }
type Group = { id: string; label: string; kind?: string; run_id?: string; files: FileRow[] }
type Proposal = { id: string; kind: string; title?: string; summary?: string; status?: string; payload?: Record<string, unknown> }

export default function ArtifactsPanel({ session, shell }: PanelProps) {
  const [groups, setGroups] = useState<Group[]>([])
  const [proposals, setProposals] = useState<Proposal[]>([])
  const [tab, setTab] = useState<'files' | 'proposals'>('files')
  const [error, setError] = useState('')

  useEffect(() => {
    let live = true
    void productJson<{ groups?: Group[] }>('/api/exports/tree')
      .then((row) => {
        if (live) setGroups(row.groups || [])
      })
      .catch((failure) => {
        if (live) setError((failure as Error).message)
      })
    const query = session.activeId ? `?conversation_id=${encodeURIComponent(session.activeId)}` : ''
    void json<{ artifacts?: Proposal[] }>(`/artifacts${query}`)
      .then((row) => {
        if (live) setProposals(row.artifacts || [])
      })
      .catch((failure) => {
        if (live) setError((failure as Error).message)
      })
    return () => {
      live = false
    }
    // A turn's artifact rows land while it streams and settle at its end; refetch at both edges so
    // a panel kept open during the answer does not keep showing the previous proposal list.
  }, [session.activeId, session.running])

  const total = useMemo(() => groups.reduce((count, group) => count + group.files.length, 0), [groups])

  return (
    <div data-slot="panel-artifacts" className="flex h-full min-h-0 flex-col">
      <div className="border-border flex shrink-0 gap-1 border-b px-2 py-1.5">
        <button
          type="button"
          className={
            'rounded-sm px-2 py-1 text-[12px] ' +
            (tab === 'files' ? 'bg-foreground/[0.06] text-foreground' : 'text-muted-foreground hover:text-foreground')
          }
          aria-pressed={tab === 'files'}
          onClick={() => setTab('files')}
        >
          {t('panel.artifacts.files')} {total ? `· ${total}` : ''}
        </button>
        <button
          type="button"
          className={
            'rounded-sm px-2 py-1 text-[12px] ' +
            (tab === 'proposals' ? 'bg-foreground/[0.06] text-foreground' : 'text-muted-foreground hover:text-foreground')
          }
          aria-pressed={tab === 'proposals'}
          onClick={() => setTab('proposals')}
        >
          {t('panel.artifacts.proposals')} {proposals.length ? `· ${proposals.length}` : ''}
        </button>
      </div>

      {error ? <p className="text-destructive px-3 py-2 text-[11px]">{error}</p> : null}

      <div className="min-h-0 flex-1 overflow-y-auto p-2">
        {tab === 'files' ? (
          total === 0 ? (
            <p className="text-muted-foreground p-3 text-[12px]">{t('panel.artifacts.empty')}</p>
          ) : (
            groups.map((group) => (
              <section key={group.id} className="mb-2">
                <h3 className="text-muted-foreground truncate px-1 py-1 text-[10px] uppercase tracking-wide">
                  {group.label}
                </h3>
                <div className="flex flex-col">
                  {group.files.map((file) => (
                    <button
                      key={`${group.id}/${file.name}`}
                      type="button"
                      className="hover:bg-foreground/[0.06] flex w-full items-center gap-2 rounded-sm px-2 py-1 text-start"
                      onClick={() =>
                        file.handle
                          ? shell.open('viewer', { handle: file.handle, name: file.name })
                          : undefined
                      }
                    >
                      <span className="min-w-0 flex-1 truncate text-[12px]">{file.name}</span>
                      <span className="text-muted-foreground shrink-0 text-[10px]">{fileSize(file.size)}</span>
                    </button>
                  ))}
                </div>
              </section>
            ))
          )
        ) : proposals.length === 0 ? (
          <p className="text-muted-foreground p-3 text-[12px]">{t('ai.artifactsEmpty')}</p>
        ) : (
          <div className="flex flex-col gap-2">
            <p className="text-muted-foreground px-1 text-[11px]">{t('ai.artifactApplyInChat')}</p>
            {proposals.map((row) => {
              const kindKey = `ai.artifactKind.${row.kind}`
              const title = String(row.title || row.summary || row.kind || 'artifact')
              const handle = String((row.payload || {}).handle || '')
              return (
                <div key={row.id} className="border-border bg-card flex flex-col gap-1 rounded-md border p-2.5">
                  <div className="flex min-w-0 items-baseline gap-2">
                    <span className="text-muted-foreground shrink-0 font-mono text-[10px] uppercase tracking-wide">
                      {has(kindKey) ? t(kindKey) : row.kind || 'artifact'}
                    </span>
                    <span className="min-w-0 flex-1 truncate text-[12.5px]">{title}</span>
                    <span className="text-muted-foreground shrink-0 text-[10px]">
                      {row.status === 'applied' ? t('ai.artifactApplied') : t('ai.artifactProposed')}
                    </span>
                  </div>
                  {row.summary && row.summary !== title ? (
                    <p className="text-muted-foreground line-clamp-2 text-[11px]">{row.summary}</p>
                  ) : null}
                  {row.kind === 'file' && handle ? (
                    <button
                      type="button"
                      className="border-border text-muted-foreground hover:text-foreground self-start rounded-sm border px-2 py-0.5 text-[11px]"
                      onClick={() => shell.open('viewer', { handle, name: String((row.payload || {}).name || title) })}
                    >
                      {t('panel.artifacts.open')}
                    </button>
                  ) : null}
                </div>
              )
            })}
          </div>
        )}
      </div>
    </div>
  )
}
