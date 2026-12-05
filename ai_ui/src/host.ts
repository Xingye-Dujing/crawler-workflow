/* Applying an artifact is the page's act, not the island's.
 *
 * A workflow loads onto the canvas the classic page owns; a chart is painted by the page's chart
 * viewer; a skill or plugin artifact belongs in the studio editor. The island therefore calls the
 * host's own functions when they exist and refuses BY NAME when the page cannot provide them —
 * it never keeps a second canvas writer or a second chart registry.
 */
import { post, productPost } from './api'
import { t } from './i18n'
import type { Artifact } from './model'
import type { StudioPreset } from './session-context'

type DialogOptions = { message: string; buttons: { label: string; value: unknown; primary?: boolean }[] }

export type ArtifactHost = {
  openStudio: (preset: StudioPreset) => void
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

/** What applying this workflow would change, from the page's own draft; empty when it cannot tell. */
function previewWorkflow(payload: Record<string, unknown>): string {
  const canvas = page().canvas
  if (!canvas || typeof canvas.serializeDraft !== 'function') return ''
  let before: { nodes?: Record<string, unknown>[]; connections?: Record<string, unknown>[] }
  try {
    before = canvas.serializeDraft() || {}
  } catch {
    return ''
  }
  const beforeNodes = new Map((before.nodes || []).map((node) => [String(node.id || ''), node]))
  const afterNodes = new Map(
    (payload.nodes as Record<string, unknown>[] | undefined || []).map((node) => [String(node.id || ''), node]),
  )
  let added = 0
  let changed = 0
  for (const [id, node] of afterNodes) {
    const old = beforeNodes.get(id)
    if (!old) {
      added += 1
      continue
    }
    const shape = (row: Record<string, unknown>) =>
      JSON.stringify({ type: row.type, title: row.title, params: row.params || {} })
    if (shape(old) !== shape(node)) changed += 1
  }
  let removed = 0
  for (const id of beforeNodes.keys()) if (!afterNodes.has(id)) removed += 1
  const wireKey = (row: Record<string, unknown>) => `${String(row.from || '')}->${String(row.to || '')}`
  const beforeWires = new Set((before.connections || []).map(wireKey))
  const afterWires = new Set(
    ((payload.connections as Record<string, unknown>[] | undefined) || []).map(wireKey),
  )
  let wires = 0
  for (const key of afterWires) if (!beforeWires.has(key)) wires += 1
  if (!added && !changed && !removed && !wires) return t('ai.canvasPreviewNone')
  return t('ai.canvasPreview', { added, changed, removed, wires })
}

async function applyWorkflow(
  host: ArtifactHost,
  payload: Record<string, unknown>,
  title: string,
  run: boolean,
): Promise<string> {
  const target = page()
  const workflow = target.workflow
  if (!workflow || typeof workflow.loadFromJSON !== 'function') throw new Error(t('ai.artifactNeedsCanvas'))
  const preview = previewWorkflow(payload)
  if ((preview || target.canvas?.dirty) && !(await confirm(host, preview || t('ai.confirmReplaceCanvas')))) {
    return ''
  }
  let loaded = false
  try {
    loaded = workflow.loadFromJSON(payload, { detachFile: true }) !== false
  } catch (failure) {
    throw new Error(String((failure as Error).message || failure))
  }
  if (!loaded) throw new Error(t('toast.workflowFileInvalid'))
  target.LayoutStrategy?.reset?.()
  if (run && typeof workflow.execute === 'function') await workflow.execute()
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

/** Undo the canvas step the last workflow apply created; the page's history is the only writer. */
export function undoArtifact(): string {
  const canvas = page().canvas
  if (!canvas || typeof canvas.undo !== 'function') throw new Error(t('ai.undoUnavailable'))
  canvas.undo()
  return t('ai.workflowUndone')
}

/** Returns the sentence the card shows; an empty string means the action was handed elsewhere. */
export async function applyArtifact(
  artifact: Artifact,
  host: ArtifactHost,
  options: { run?: boolean } = {},
): Promise<string> {
  const kind = String(artifact.kind || '')
  const payload = (artifact.payload || {}) as Record<string, unknown>
  const title = String(artifact.title || payload.title || payload.name || artifact.summary || kind)
  if (isWorkflow(kind)) return applyWorkflow(host, payload, title, Boolean(options.run))
  if (kind === 'chart_spec') return renderChart(payload)
  if (kind === 'memory') return remember(String(payload.text || ''))
  if (kind === 'skill_draft') {
    host.openStudio({ tab: 'skills', skill: payload })
    return ''
  }
  if (kind === 'plugin_manifest' || kind === 'plugin') {
    host.openStudio({ tab: 'plugins', manifest: JSON.stringify(payload, null, 2) })
    return ''
  }
  await host.implement(t('ai.artifactImplementAsk', { title }))
  return ''
}
