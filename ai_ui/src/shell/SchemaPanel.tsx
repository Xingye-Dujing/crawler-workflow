/* The data-first renderer: a panel that declared a view instead of shipping code.
 *
 * It only reads. A schema panel cannot trigger a write, so a third-party data pack has no code
 * path into the page; an editor or an action surface needs a client half or a built-in renderer. */
import { useEffect, useState } from 'react'

import { t } from '../i18n'
import { callPanel } from './actions'
import type { PanelEntry } from './boot'
import type { PanelParams } from './store'

type Schema = { view?: string; operation?: string; columns?: string[] }

function rowsOf(answer: unknown): Record<string, unknown>[] {
  if (Array.isArray(answer)) return answer as Record<string, unknown>[]
  if (answer && typeof answer === 'object') {
    const row = answer as Record<string, unknown>
    for (const key of ['rows', 'items', 'entries', 'results', 'files', 'data']) {
      if (Array.isArray(row[key])) return row[key] as Record<string, unknown>[]
    }
  }
  return []
}

function cell(value: unknown): string {
  if (value === null || value === undefined) return ''
  if (typeof value === 'object') return JSON.stringify(value).slice(0, 200)
  return String(value)
}

export function SchemaPanel({ entry, params }: { entry: PanelEntry; params: PanelParams }) {
  const schema = (entry.schema || {}) as Schema
  const operation = String(schema.operation || entry.resources[0] || '')
  const [answer, setAnswer] = useState<unknown>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!operation) {
      setError(t('panel.schema.noOperation'))
      return
    }
    let live = true
    setError('')
    callPanel(entry.id, operation, (params.args as Record<string, unknown>) || {})
      .then((value) => {
        if (live) setAnswer(value)
      })
      .catch((failure) => {
        if (live) setError((failure as Error).message)
      })
    return () => {
      live = false
    }
  }, [entry.id, operation, params.args])

  if (error) return <p className="text-destructive p-3 text-[11px]">{error}</p>
  if (answer === null) {
    return <p className="text-muted-foreground p-3 text-[11px]">{t('panel.loadingData')}</p>
  }

  const view = String(schema.view || 'list')
  if (view === 'list') {
    const rows = rowsOf(answer)
    if (!rows.length) return <p className="text-muted-foreground p-3 text-[12px]">{t('panel.schema.empty')}</p>
    const declared = Array.isArray(schema.columns) ? schema.columns : []
    const columns = declared.length ? declared : Object.keys(rows[0])
    return (
      <div className="overflow-auto p-2">
        <table className="w-full border-collapse text-[11px]">
          <thead>
            <tr>
              {columns.map((name) => (
                <th key={name} className="border-border bg-foreground/[0.04] border-b px-2 py-1 text-start font-medium">
                  {name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, index) => (
              <tr key={index}>
                {columns.map((name) => (
                  <td key={name} className="border-border/60 max-w-72 truncate border-b px-2 py-1 align-top">
                    {cell(row[name])}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    )
  }

  if (view === 'detail') {
    const row = (answer && typeof answer === 'object' ? answer : {}) as Record<string, unknown>
    return (
      <dl className="flex flex-col gap-1 p-3 text-[12px]">
        {Object.entries(row)
          .filter(([, value]) => value === null || typeof value !== 'object')
          .map(([key, value]) => (
            <div key={key} className="flex gap-2">
              <dt className="text-muted-foreground w-32 shrink-0">{key}</dt>
              <dd className="min-w-0 flex-1 break-words">{cell(value)}</dd>
            </div>
          ))}
      </dl>
    )
  }

  if (view === 'stats') {
    const row = (answer && typeof answer === 'object' ? answer : {}) as Record<string, unknown>
    const numbers = Object.entries(row).filter(([, value]) => typeof value === 'number')
    return (
      <div className="flex flex-wrap gap-2 p-3">
        {numbers.length === 0 ? (
          <p className="text-muted-foreground text-[12px]">{t('panel.schema.empty')}</p>
        ) : (
          numbers.map(([key, value]) => (
            <div key={key} className="border-border rounded-sm border px-3 py-2">
              <div className="text-muted-foreground text-[10px] uppercase tracking-wide">{key}</div>
              <div className="text-[16px] tabular-nums">{String(value)}</div>
            </div>
          ))
        )}
      </div>
    )
  }

  return <p className="text-destructive p-3 text-[11px]">{t('panel.schema.unsupported', { view })}</p>
}
