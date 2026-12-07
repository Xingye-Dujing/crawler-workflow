/* One produced file: PDF pages, a CSV table, Markdown/text, an image.
 *
 * The bytes come from `/api/documents/<handle>` (a signed handle, never a path); text is read
 * through the bounded `/text` route so a huge CSV cannot freeze the panel. */
import { useEffect, useState } from 'react'

import { productJson, productUrl } from '../../api'
import { t } from '../../i18n'
import { fileSize } from '../../shell/format'
import type { PanelProps } from '../../shell/types'

type Meta = { name: string; group: string; mime: string; kind: string; viewable: boolean; size: number }
type TextAnswer = { text: string; truncated: boolean; kind: string; pages?: number }

const MAX_ROWS = 200

function parseCsv(text: string): string[][] {
  const rows: string[][] = []
  let row: string[] = []
  let cell = ''
  let quoted = false
  for (let index = 0; index < text.length; index += 1) {
    const char = text[index]
    if (quoted) {
      if (char === '"') {
        if (text[index + 1] === '"') {
          cell += '"'
          index += 1
        } else {
          quoted = false
        }
      } else {
        cell += char
      }
    } else if (char === '"') {
      quoted = true
    } else if (char === ',') {
      row.push(cell)
      cell = ''
    } else if (char === '\n') {
      row.push(cell)
      rows.push(row)
      row = []
      cell = ''
      if (rows.length > MAX_ROWS) break
    } else if (char !== '\r') {
      cell += char
    }
  }
  if (cell || row.length) {
    row.push(cell)
    rows.push(row)
  }
  return rows
}

function CsvTable({ text }: { text: string }) {
  const rows = parseCsv(text)
  if (!rows.length) return <p className="text-muted-foreground p-3 text-[12px]">{t('panel.artifacts.empty')}</p>
  const [head, ...body] = rows
  const shown = body.slice(0, MAX_ROWS)
  return (
    <div className="flex flex-col gap-2 p-3">
      <div className="border-border overflow-auto rounded-sm border">
        <table className="w-full border-collapse text-[11px]">
          <thead>
            <tr>
              {head.map((cell, index) => (
                <th key={index} className="border-border bg-foreground/[0.04] border-b px-2 py-1 text-start font-medium">
                  {cell}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((row, index) => (
              <tr key={index}>
                {row.map((cell, cellIndex) => (
                  <td key={cellIndex} className="border-border/60 border-b px-2 py-1 align-top">
                    {cell}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="text-muted-foreground text-[11px]">
        {t('panel.viewer.rows', { from: 1, to: shown.length, total: body.length })}
        {body.length > shown.length ? ` · ${t('panel.viewer.truncated')}` : ''}
      </p>
    </div>
  )
}

export default function ViewerPanel({ params }: PanelProps) {
  const handle = String(params.handle || '')
  const [meta, setMeta] = useState<Meta | null>(null)
  const [body, setBody] = useState<TextAnswer | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!handle) return
    let live = true
    setMeta(null)
    setBody(null)
    setError('')
    void productJson<Meta & { ok: boolean }>(`/api/documents/${encodeURIComponent(handle)}/meta`)
      .then(async (row) => {
        if (!live) return
        setMeta(row)
        if (['csv', 'markdown', 'text', 'json'].includes(row.kind)) {
          const answer = await productJson<TextAnswer & { ok: boolean }>(
            `/api/documents/${encodeURIComponent(handle)}/text`,
          )
          if (live) setBody(answer)
        }
      })
      .catch((failure) => {
        if (live) setError((failure as Error).message)
      })
    return () => {
      live = false
    }
  }, [handle])

  if (!handle) {
    return <p className="text-muted-foreground flex h-full items-center justify-center p-6 text-[12px]">{t('panel.viewer.empty')}</p>
  }
  if (error) {
    return <p className="text-destructive flex h-full items-center justify-center p-6 text-[12px]">{t('panel.viewer.failed', { detail: error })}</p>
  }
  if (!meta) {
    return <p className="text-muted-foreground flex h-full items-center justify-center p-6 text-[12px]">{t('panel.viewer.loading')}</p>
  }

  const url = productUrl(`/api/documents/${encodeURIComponent(handle)}`)
  let content
  if (meta.kind === 'pdf') {
    content = <iframe src={url} title={meta.name} className="border-border h-full w-full border-0" />
  } else if (meta.kind === 'image') {
    content = (
      <div className="flex h-full items-center justify-center p-3">
        <img src={url} alt={meta.name} className="max-h-full max-w-full object-contain" />
      </div>
    )
  } else if (meta.kind === 'csv') {
    content = body ? <CsvTable text={body.text} /> : <p className="text-muted-foreground p-3 text-[12px]">{t('panel.viewer.loading')}</p>
  } else if (!meta.viewable || meta.kind === 'file') {
    // A kind the panel has no reader for (docx, xlsx, an archive) is not "still loading": say so
    // and keep the download link, instead of a spinner that never ends.
    content = (
      <div className="text-muted-foreground flex h-full flex-col items-center justify-center gap-2 p-6 text-center text-[12px]">
        <p>{t('panel.viewer.unsupported')}</p>
        <a
          href={url}
          download={meta.name}
          className="border-border text-muted-foreground hover:text-foreground rounded-sm border px-2 py-0.5 text-[11px]"
        >
          {t('panel.viewer.download')}
        </a>
      </div>
    )
  } else if (body) {
    content = (
      <pre className="whitespace-pre-wrap break-words p-3 font-mono text-[12px] leading-5">{body.text}</pre>
    )
  } else {
    content = <p className="text-muted-foreground p-3 text-[12px]">{t('panel.viewer.loading')}</p>
  }

  return (
    <div data-slot="panel-viewer" className="flex h-full min-h-0 flex-col">
      <div className="border-border flex shrink-0 items-center gap-2 border-b px-3 py-2">
        <span className="min-w-0 flex-1 truncate text-[12.5px]">{meta.name}</span>
        <span className="text-muted-foreground shrink-0 text-[10px]">{fileSize(meta.size)}</span>
        <a
          href={url}
          download={meta.name}
          className="border-border text-muted-foreground hover:text-foreground shrink-0 rounded-sm border px-2 py-0.5 text-[11px]"
        >
          {t('panel.viewer.download')}
        </a>
      </div>
      <div className="min-h-0 flex-1 overflow-auto">{content}</div>
    </div>
  )
}
