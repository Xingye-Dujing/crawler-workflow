/* The change walkthrough above a card's actions: the server's own answer, painted once.
 *
 * The card never diffs an artifact against the canvas itself — the server already validates and
 * describes it (`/artifacts/preview`), and a second opinion here would drift. A kind that publishes
 * no preview answers `ai.preview.unknown` by name, and the panel simply shows no walkthrough.
 */
import { useEffect, useRef, useState } from 'react'

import { previewArtifact, type ArtifactPreview as Preview } from './api'
import { canvasDraft } from './host'
import { useSession } from './session-context'
import { t } from '@/i18n'

/** The action marker's word and colour; an unknown action prints itself, never nothing. */
const ACTIONS: Record<string, { label: string; tone: string }> = {
  add: { label: 'ai.preview.add', tone: 'text-foreground' },
  change: { label: 'ai.preview.change', tone: 'text-muted-foreground' },
  remove: { label: 'ai.preview.remove', tone: 'text-destructive' },
  wire: { label: 'ai.preview.wire', tone: 'text-muted-foreground' },
  info: { label: 'ai.preview.info', tone: 'text-muted-foreground' },
}

export function ArtifactPreview({
  kind,
  payload,
  onPreview,
}: {
  kind: string
  payload: Record<string, unknown>
  onPreview?: (summary: string) => void
}) {
  const [preview, setPreview] = useState<Preview | null>(null)
  const [near, setNear] = useState(false)
  const boxRef = useRef<HTMLDivElement>(null)
  const answered = useRef(onPreview)
  answered.current = onPreview
  // The server publishes which kinds it can describe; the panel keeps no list of its own.
  const advertised = useSession().bootstrap?.preview_kinds || []
  const previewable = advertised.includes(kind)
  // The payload object is rebuilt on every render; its serialised form is what decides a reload.
  const signature = JSON.stringify(payload)

  // A long transcript mounts every artifact card at once. Each preview serialises the canvas and
  // posts it, so an off-screen card waits until it is near the viewport before asking.
  useEffect(() => {
    const element = boxRef.current
    if (!element || typeof IntersectionObserver === 'undefined') {
      setNear(true)
      return undefined
    }
    const observer = new IntersectionObserver(
      (entries) => {
        if (!entries.some((entry) => entry.isIntersecting)) return
        setNear(true)
        observer.disconnect()
      },
      { rootMargin: '200px' },
    )
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    if (!previewable || !near) return undefined
    let live = true
    setPreview(null)
    previewArtifact(kind, JSON.parse(signature) as Record<string, unknown>, canvasDraft())
      .then((answer) => {
        if (!live) return
        setPreview(answer)
        answered.current?.(answer.summary)
      })
      .catch((failure: { message?: string }) => {
        // The kind was advertised, so a failure here is a real defect; the card still applies.
        if (live) console.warn('artifact preview failed', failure)
      })
    return () => {
      live = false
    }
  }, [kind, previewable, signature, near])

  if (!preview) {
    return <div ref={boxRef} aria-hidden className="h-0" />
  }
  return (
    <div
      data-slot="artifact-preview"
      className="border-border bg-card/60 flex max-h-56 flex-col gap-2 overflow-auto rounded-md border px-3 py-2"
    >
      {preview.summary ? (
        <p className="text-muted-foreground m-0 text-[11px] leading-4">{preview.summary}</p>
      ) : null}
      {preview.steps.length ? (
        <ol className="m-0 flex list-none flex-col gap-1 p-0">
          {preview.steps.map((step, index) => {
            const action = ACTIONS[step.action] || { label: '', tone: 'text-muted-foreground' }
            return (
              <li key={index} className="flex items-baseline gap-2 text-[12px] leading-5">
                <span className={`w-10 shrink-0 text-[10px] uppercase tracking-wide ${action.tone}`}>
                  {action.label ? t(action.label) : step.action}
                </span>
                <span className="min-w-0 flex-1 break-words">
                  {step.title}
                  {step.detail ? <span className="text-muted-foreground"> · {step.detail}</span> : null}
                </span>
              </li>
            )
          })}
        </ol>
      ) : null}
      {preview.warnings.map((warning, index) => (
        <p key={index} className="text-destructive m-0 text-[11px] leading-4">
          {warning}
        </p>
      ))}
    </div>
  )
}
