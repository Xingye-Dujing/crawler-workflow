/* A read-only block the model asked the panel to draw.
 *
 * The vocabulary is declared once on the server (`backend/ai/ui_blocks.py`); this file is its
 * renderer, not a second catalogue: an unknown name draws the refusal sentence instead of guessing.
 * Every colour is an OMM-ZEN token, so a block reads as this product rather than as a chart library.
 */
import { t } from '@/i18n'
import { cn } from '@/lib/utils'
import { mono, paper } from '@/components/assistant-ui/elements/surfaces'

export type UiBlockNode = { type?: string; [key: string]: unknown }

type Tone = 'neutral' | 'info' | 'success' | 'warning' | 'error'

const TONE: Record<Tone, string> = {
  neutral: 'border-border text-foreground',
  info: 'border-foreground/30 text-foreground',
  success: 'border-(--ok)/40 text-(--ok)',
  warning: 'border-(--warn)/40 text-(--warn)',
  error: 'border-(--err)/40 text-(--err)',
}

/* Four token colours for a series; a fifth series is not allowed by the server's bound. */
const SERIES_COLOURS = ['var(--ink)', 'var(--ok)', 'var(--warn)', 'var(--err)']

const STAT_TONE: Record<Tone, string> = {
  neutral: '',
  info: '',
  success: 'text-(--ok)',
  warning: 'text-(--warn)',
  error: 'text-(--err)',
}

const toneOf = (value: unknown): Tone =>
  value === 'info' || value === 'success' || value === 'warning' || value === 'error' ? value : 'neutral'

const text = (value: unknown): string => (value === null || value === undefined ? '' : String(value))

const number = (value: unknown): number => {
  const parsed = typeof value === 'number' ? value : Number(value)
  return Number.isFinite(parsed) ? parsed : 0
}

const children = (node: UiBlockNode): UiBlockNode[] =>
  Array.isArray(node.children) ? (node.children.filter((child) => child && typeof child === 'object') as UiBlockNode[]) : []

function Table({ columns, rows }: { columns: unknown; rows: unknown }) {
  const head = Array.isArray(columns) ? columns.map(text) : []
  const body = Array.isArray(rows) ? (rows as unknown[][]) : []
  if (!head.length) return null
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-[11.5px]">
        <thead>
          <tr>
            {head.map((label, index) => (
              <th
                key={index}
                className="border-border/60 text-muted-foreground border-b px-2 py-1 text-start font-medium"
              >
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {body.map((row, rowIndex) => (
            <tr key={rowIndex}>
              {head.map((_, cellIndex) => (
                <td key={cellIndex} className="border-border/40 border-b px-2 py-1 align-top">
                  {text((row || [])[cellIndex])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Bars({ labels, series, unit }: { labels: unknown; series: unknown; unit: unknown }) {
  const names = Array.isArray(labels) ? labels.map(text) : []
  const lines = (Array.isArray(series) ? series : []) as { name?: unknown; values?: unknown[] }[]
  const values = lines.map((line) => (Array.isArray(line.values) ? line.values.map(number) : []))
  const peak = Math.max(1, ...values.flat().map((value) => Math.abs(value)))
  if (!names.length || !lines.length) return null
  return (
    <div className="flex flex-col gap-1.5">
      {lines.length > 1 ? (
        <div className="flex flex-wrap items-center gap-2">
          {lines.map((line, index) => (
            <span key={index} className={cn(mono, 'text-muted-foreground flex items-center gap-1')}>
              <span
                aria-hidden
                className="inline-block size-1.5 rounded-full"
                style={{ background: SERIES_COLOURS[index % SERIES_COLOURS.length] }}
              />
              {text(line.name) || `#${index + 1}`}
            </span>
          ))}
        </div>
      ) : null}
      {names.map((label, labelIndex) => (
        <div key={labelIndex} className="flex items-center gap-2">
          <span className="text-muted-foreground w-20 shrink-0 truncate text-[11px]" title={label}>
            {label}
          </span>
          <span className="flex min-w-0 flex-1 flex-col gap-0.5">
            {lines.map((line, seriesIndex) => {
              const value = number((line.values || [])[labelIndex])
              const width = Math.max(1, Math.round((Math.abs(value) / peak) * 100))
              return (
                <span key={seriesIndex} className="flex items-center gap-1">
                  <span
                    aria-hidden
                    className="h-1.5 rounded-full"
                    style={{ width: `${width}%`, background: SERIES_COLOURS[seriesIndex % SERIES_COLOURS.length] }}
                  />
                  {lines.length === 1 ? (
                    <span className={cn(mono, 'text-muted-foreground tabular-nums')}>
                      {value}
                      {text(unit)}
                    </span>
                  ) : null}
                </span>
              )
            })}
          </span>
        </div>
      ))}
    </div>
  )
}

function Lines({ labels, series }: { labels: unknown; series: unknown }) {
  const names = Array.isArray(labels) ? labels.map(text) : []
  const lines = (Array.isArray(series) ? series : []) as { name?: unknown; values?: unknown[] }[]
  const values = lines.map((line) => (Array.isArray(line.values) ? line.values.map((v) => (v === null ? null : number(v))) : []))
  const all = values.flat().filter((value): value is number => value !== null)
  if (!names.length || !lines.length || !all.length) return null
  const min = Math.min(...all)
  const max = Math.max(...all)
  const span = max - min || 1
  const step = names.length > 1 ? 100 / (names.length - 1) : 100
  const y = (value: number) => 32 - ((value - min) / span) * 30 - 1
  return (
    <div className="flex flex-col gap-1">
      <svg viewBox="0 0 100 32" preserveAspectRatio="none" className="h-10 w-full" role="img">
        {values.map((line, index) => {
          let segment: string[] = []
          const segments: string[] = []
          line.forEach((value, point) => {
            if (value === null) {
              if (segment.length) segments.push(segment.join(' '))
              segment = []
              return
            }
            segment.push(`${(point * step).toFixed(2)},${y(value).toFixed(2)}`)
          })
          if (segment.length) segments.push(segment.join(' '))
          return segments.map((points, part) => (
            <polyline
              key={`${index}-${part}`}
              points={points}
              fill="none"
              stroke={SERIES_COLOURS[index % SERIES_COLOURS.length]}
              strokeWidth={1.5}
              strokeLinecap="round"
              vectorEffect="non-scaling-stroke"
            />
          ))
        })}
      </svg>
      <div className={cn(mono, 'text-muted-foreground flex justify-between tabular-nums')}>
        <span>{names[0]}</span>
        <span>
          {min}–{max}
        </span>
        <span>{names[names.length - 1]}</span>
      </div>
    </div>
  )
}

function NodeView({ node, depth }: { node: UiBlockNode; depth: number }) {
  if (depth > 8) return null
  const name = text(node.type)
  switch (name) {
    case 'Stack':
      return <div className="flex flex-col gap-2">{children(node).map((child, index) => (
        <NodeView key={index} node={child} depth={depth + 1} />
      ))}</div>
    case 'Row':
      return <div className="flex flex-wrap items-stretch gap-2 [&>*]:min-w-0 [&>*]:flex-1">{children(node).map((child, index) => (
        <NodeView key={index} node={child} depth={depth + 1} />
      ))}</div>
    case 'Card':
      return (
        <section className={cn(paper, 'flex min-w-0 flex-col gap-2 rounded-lg p-3')}>
          {text(node.title) ? <p className="text-[12.5px] font-medium">{text(node.title)}</p> : null}
          {children(node).map((child, index) => (
            <NodeView key={index} node={child} depth={depth + 1} />
          ))}
        </section>
      )
    case 'Text':
      return <p className="whitespace-pre-wrap text-[12.5px] leading-6">{text(node.text)}</p>
    case 'Callout': {
      const tone = toneOf(node.tone)
      return (
        <div className={cn('border-s-2 ps-2.5', TONE[tone])}>
          {text(node.title) ? <p className="text-[12px] font-medium">{text(node.title)}</p> : null}
          <p className="text-[12px] leading-5 whitespace-pre-wrap">{text(node.text)}</p>
        </div>
      )
    }
    case 'Badge': {
      const tone = toneOf(node.tone)
      return (
        <span className={cn('inline-flex w-fit items-center rounded-full border px-2 py-0.5 text-[10.5px]', TONE[tone])}>
          {text(node.label)}
        </span>
      )
    }
    case 'Divider':
      return <hr className="border-border/60" />
    case 'Stat': {
      const tone = toneOf(node.tone)
      return (
        <div className="flex min-w-0 flex-col gap-0.5">
          <span className="text-muted-foreground text-[11px]">{text(node.label)}</span>
          <span className={cn('text-[18px] font-medium tabular-nums', STAT_TONE[tone])}>{text(node.value)}</span>
          {text(node.delta) ? <span className={cn(mono, 'text-muted-foreground')}>{text(node.delta)}</span> : null}
        </div>
      )
    }
    case 'KeyValue': {
      const rows = (Array.isArray(node.items) ? node.items : []) as { label?: unknown; value?: unknown }[]
      return (
        <dl className="grid grid-cols-[minmax(4rem,auto)_1fr] gap-x-3 gap-y-1 text-[11.5px]">
          {rows.map((row, index) => (
            <div key={index} className="contents">
              <dt className="text-muted-foreground truncate">{text(row.label)}</dt>
              <dd className="min-w-0 truncate tabular-nums">{text(row.value)}</dd>
            </div>
          ))}
        </dl>
      )
    }
    case 'Table':
      return <Table columns={node.columns} rows={node.rows} />
    case 'Progress': {
      const max = number(node.max) > 0 ? number(node.max) : 100
      const value = Math.min(Math.max(number(node.value), 0), max)
      return (
        <div className="flex flex-col gap-1">
          <div className="flex items-baseline justify-between gap-2">
            <span className="text-[11.5px]">{text(node.label)}</span>
            <span className={cn(mono, 'text-muted-foreground tabular-nums')}>
              {value} / {max}
            </span>
          </div>
          <span aria-hidden className="bg-foreground/[0.07] h-1.5 w-full overflow-hidden rounded-full">
            <span className="bg-foreground/45 block h-full rounded-full" style={{ width: `${(value / max) * 100}%` }} />
          </span>
        </div>
      )
    }
    case 'BarChart':
      return <Bars labels={node.labels} series={node.series} unit={node.unit} />
    case 'LineChart':
      return <Lines labels={node.labels} series={node.series} />
    default:
      return <p className={cn(mono, 'text-muted-foreground')}>{t('ai.uiBlock.unknown', { type: name || '—' })}</p>
  }
}

export function UiBlockView({ block, className }: { block: UiBlockNode; className?: string }) {
  return (
    <div data-slot="ui-block" className={cn('aui-enter-soft flex w-full min-w-0 flex-col gap-2', className)}>
      <NodeView node={block} depth={0} />
    </div>
  )
}
