/* Applying an artifact is the page's act, not the island's.
 *
 * A workflow loads onto the canvas the classic page owns; a chart is painted by the page's chart
 * viewer; a skill or plugin artifact belongs in the studio editor. The island therefore calls the
 * host's own functions when they exist and refuses BY NAME when the page cannot provide them —
 * it never keeps a second canvas writer or a second chart registry.
 */
import { post, productPost } from './api'
import { t } from './i18n'
import { askConfirm } from './confirm'
import type { Artifact } from './model'
import { previewFor } from './shell/contributions'

type DialogOptions = { message: string; buttons: { label: string; value: unknown; primary?: boolean }[] }

export type ArtifactHost = {
  /** Opens one island panel with the artifact's payload already in its editor. */
  openPanel: (id: string, params?: Record<string, unknown>) => void
  /** Sends a proposal back to the assistant when the kind has no mechanical writer of its own. */
  implement: (text: string) => Promise<unknown>
  /** A dirty canvas asks before it is replaced; the page's one dialog shell answers. */
  confirm?: (options: DialogOptions) => Promise<unknown>
}

type Page = typeof globalThis & {
  workflow?: {
    loadFromJSON?: (payload: Record<string, unknown>, options?: { detachFile?: boolean }) => boolean | void
    execute?: () => Promise<unknown>
  }
  canvas?: {
    dirty?: boolean
    undo?: () => void
    /** The canvas's current undo depth; the artifact card undoes back to the depth it applied at. */
    historyDepth?: () => number
    serializeDraft?: () => { nodes?: Record<string, unknown>[]; connections?: Record<string, unknown>[] }
  }
  LayoutStrategy?: { reset?: () => void }
  showDialog?: (options: DialogOptions) => Promise<unknown>
  renderChartPreview?: (result: unknown) => unknown
}

type HostBridge = {
  workflow?: Page['workflow']
  canvas?: Page['canvas']
  LayoutStrategy?: Page['LayoutStrategy']
  showDialog?: Page['showDialog']
  renderChartPreview?: Page['renderChartPreview']
}

/* The classic page lends these through one getter bridge (`app.js`): its canvas and workflow are
 * global lexical `const`s, invisible as window properties to this module. A page without the
 * bridge (the /ai2 preview) falls back to its own globals, and a missing writer is refused. */
const page = (): Page => {
  const bridge = (globalThis as { __cixiHost?: HostBridge }).__cixiHost
  return (bridge as Page | undefined) ?? (globalThis as Page)
}

/** A kind name that omits the `_draft` suffix still names the same canvas artifact. */
function isWorkflow(kind: string): boolean {
  return kind === 'workflow' || kind === 'workflow_draft'
}

function confirm(host: ArtifactHost, message = t('ai.confirmReplaceCanvas')): Promise<unknown> {
  const dialog = host.confirm ?? page().showDialog
  if (!dialog) return Promise.resolve(false)
  return dialog({
    message,
    buttons: [
      { label: t('dialog.cancel'), value: false },
      { label: t('dialog.confirm'), value: true, primary: true },
    ],
  })
}

/** A destructive action's yes/no, answered by the page's one dialog shell.
 *
 * The product page lends `showDialog`; the standalone `/ai2` preview has no host page, so the
 * island draws its own confirmation there (`ConfirmHost`). A dismissed dialog is a no.
 */
export async function confirmAction(message: string): Promise<boolean> {
  const dialog = page().showDialog
  if (!dialog) return askConfirm(message)
  const answer = await dialog({
    message,
    buttons: [
      { label: t('dialog.cancel'), value: false },
      { label: t('dialog.confirm'), value: true, primary: true },
    ],
  })
  return answer === true
}

/** What the canvas holds right now, so the server can describe a replacement; null without a canvas. */
export function canvasDraft(): Record<string, unknown> | null {
  const canvas = page().canvas
  if (!canvas || typeof canvas.serializeDraft !== 'function') return null
  try {
    return (canvas.serializeDraft() as Record<string, unknown>) || null
  } catch {
    return null
  }
}

/** The one canvas step an apply may take back: which card, where it started, where it ended. */
let lastApply: { seq: number; depth: number; depthEnd: number } | null = null
let applySeq = 0

function canvasDepth(): number | null {
  const canvas = page().canvas
  if (!canvas || typeof canvas.historyDepth !== 'function') return null
  try {
    const depth = Number(canvas.historyDepth())
    return Number.isFinite(depth) ? depth : null
  } catch {
    return null
  }
}

async function applyWorkflow(
  host: ArtifactHost,
  payload: Record<string, unknown>,
  title: string,
  run: boolean,
  preview: string,
): Promise<string> {
  const target = page()
  const workflow = target.workflow
  if (!workflow || typeof workflow.loadFromJSON !== 'function') throw new Error(t('ai.artifactNeedsCanvas'))
  // The server described the change (summary + walkthrough) before the reader pressed anything; the
  // confirmation repeats that sentence instead of computing a second, possibly different diff here.
  if ((preview || target.canvas?.dirty) && !(await confirm(host, preview || t('ai.confirmReplaceCanvas')))) {
    return ''
  }
  const depth = canvasDepth()
  let loaded = false
  try {
    loaded = workflow.loadFromJSON(payload, { detachFile: true }) !== false
  } catch (failure) {
    throw new Error(String((failure as Error).message || failure))
  }
  if (!loaded) throw new Error(t('toast.workflowFileInvalid'))
  applySeq += 1
  lastApply = { seq: applySeq, depth: depth ?? -1, depthEnd: -1 }
  target.LayoutStrategy?.reset?.()
  // Record where THIS apply ended. An undo may only walk back to this exact depth: a later edit
  // means the reader changed the canvas, and silently peeling those edits off is data loss.
  lastApply.depthEnd = canvasDepth() ?? -1
  if (run && typeof workflow.execute === 'function') {
    try {
      await workflow.execute()
    } catch (failure) {
      // The canvas was replaced before the run started; keep the apply token so the card can still
      // take it back, and say what happened instead of leaving an applied canvas with no undo.
      return t('ai.workflowRunFailed', {
        name: title,
        detail: String((failure as Error).message || failure),
      })
    }
  }
  return t('ai.workflowApplied', { name: title })
}

async function renderChart(payload: Record<string, unknown>): Promise<string> {
  const prepared = await post<{ request?: Record<string, unknown> }>('/chart/preview', { spec: payload })
  const result = await productPost('/api/visualize/render', prepared.request || {})
  const paint = page().renderChartPreview
  if (typeof paint !== 'function') throw new Error(t('ai.chartPainterMissing'))
  paint(result)
  return t('ai.chartRendered')
}

async function remember(text: string): Promise<string> {
  const payload = await post<{ duplicate?: boolean }>('/memories', { text })
  return t(payload.duplicate ? 'ai.memoryDuplicate' : 'ai.memorySaved')
}

/** Undo the canvas step the last workflow apply created; the page's history is the only writer.
 *
 * `seq` is the token the card was handed when it applied: only the apply that is still the last one
 * may be taken back, so an older card cannot silently undo a newer one. The undo walks the history
 * back to the depth that apply started at, but ONLY while the canvas still sits at the depth the
 * apply ended at. A later edit is never silently discarded; the reader is told to undo first.
 */
export function undoArtifact(seq = 0): string {
  const canvas = page().canvas
  if (!canvas || typeof canvas.undo !== 'function') throw new Error(t('ai.undoUnavailable'))
  if (!lastApply || seq !== lastApply.seq) throw new Error(t('ai.undoUnavailable'))
  const depth = lastApply.depth
  const depthEnd = lastApply.depthEnd
  const current = canvasDepth()
  if (depthEnd >= 0 && current !== null && current !== depthEnd) {
    throw new Error(t('ai.undoAfterEdits'))
  }
  lastApply = null
  if (depth >= 0 && current !== null) {
    let guard = 0
    while (guard < 50 && (canvasDepth() ?? depth) > depth) {
      canvas.undo()
      guard += 1
    }
  } else {
    canvas.undo()
  }
  return t('ai.workflowUndone')
}

/** The token naming the current last apply; a card stores it to earn the undo button. */
export function lastApplySeq(): number {
  return lastApply?.seq || 0
}

/** Returns the sentence the card shows; an empty string means the action was handed elsewhere. */
export async function applyArtifact(
  artifact: Artifact,
  host: ArtifactHost,
  options: { run?: boolean; preview?: string } = {},
): Promise<string> {
  const kind = String(artifact.kind || '')
  const payload = (artifact.payload || {}) as Record<string, unknown>
  const title = String(artifact.title || payload.title || payload.name || artifact.summary || kind)
  if (isWorkflow(kind)) return applyWorkflow(host, payload, title, Boolean(options.run), String(options.preview || ''))
  if (kind === 'chart_spec') return renderChart(payload)
  if (kind === 'memory') return remember(String(payload.text || ''))
  if (kind === 'file') {
    const handle = String(payload.handle || '')
    if (handle) host.openPanel('viewer', { handle, name: String(payload.name || '') })
    return ''
  }
  if (kind === 'skill_draft') {
    host.openPanel('skills', { skill: payload })
    return ''
  }
  if (kind === 'plugin_manifest' || kind === 'plugin') {
    host.openPanel('plugins', { manifest: JSON.stringify(payload, null, 2) })
    return ''
  }
  // A loaded panel may render a kind of its own (a file format, a card). The product kinds above
  // are decided first, so a contribution can add a kind but never shadow one.
  const contributed = previewFor(kind)
  if (contributed) return contributed.apply(artifact, host, options)
  await host.implement(t('ai.artifactImplementAsk', { title }))
  return ''
}
