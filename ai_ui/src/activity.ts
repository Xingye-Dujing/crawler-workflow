/* What the assistant is doing right now, as one line the panel can always show.
 *
 * A turn is a sequence of blocks (thinking, text, tool calls), and the last one is the current
 * work: a running tool names its own job, streaming text is writing the answer, and an empty
 * running turn is thinking. A tool call the model is still composing arrives as `tool_draft`
 * (the arguments are not on the wire yet), which is what lets the panel say “generating the
 * question card” before the card exists. Everything here is pure data: no DOM, no fetch.
 */
import { t } from './i18n'
import type { Block, Item, Question, ToolProgress } from './model'

type AssistantItem = Extract<Item, { kind: 'assistant' }>
type ToolBlock = Extract<Block, { type: 'tool' }>

export type Activity = {
  key: string
  params?: Record<string, string>
  note?: string
  done?: number
  total?: number
}

const ARTIFACT_ACTIVITY: Record<string, string> = {
  workflow: 'ai.activity.workflowDraft',
  workflow_draft: 'ai.activity.workflowDraft',
  chart_spec: 'ai.activity.chart',
  report: 'ai.activity.report',
  memory: 'ai.activity.memory',
  skill_draft: 'ai.activity.skillDraft',
  plugin: 'ai.activity.plugin',
  plugin_manifest: 'ai.activity.plugin',
  monitor: 'ai.activity.monitor',
  ui_block: 'ai.activity.uiBlock',
}

const TOOL_ACTIVITY: Record<string, string> = {
  ask_user_question: 'ai.activity.questionCard',
  request_approval: 'ai.activity.approvalCard',
  update_plan: 'ai.activity.plan',
  task: 'ai.activity.subagent',
  run_cmd: 'ai.activity.command',
  term_lookup: 'ai.activity.term',
  workspace_import: 'ai.activity.workspace',
  web_search: 'ai.activity.web',
  fetch_url: 'ai.activity.web',
  models_catalog: 'ai.activity.model',
  list_datasets: 'ai.activity.dataset',
  request_dataset_access: 'ai.activity.dataset',
  list_runs: 'ai.activity.run',
  rerun_node: 'ai.activity.run',
  app_errors: 'ai.activity.run',
  docs_search: 'ai.activity.catalog',
  ai_coverage: 'ai.activity.catalog',
  catbus_status: 'ai.activity.catalog',
  chart_catalog: 'ai.activity.catalog',
  analysis_catalog: 'ai.activity.catalog',
  process_catalog: 'ai.activity.catalog',
}

const TOOL_PREFIX_ACTIVITY: [string, string][] = [
  ['browser_', 'ai.activity.browser'],
  ['scholar_', 'ai.activity.scholar'],
  ['dataset_', 'ai.activity.dataset'],
  ['python_', 'ai.activity.python'],
  ['workflow_', 'ai.activity.workflow'],
  ['canvas_', 'ai.activity.canvas'],
  ['run_', 'ai.activity.run'],
  ['apply_', 'ai.activity.run'],
  ['model_', 'ai.activity.model'],
  ['export_', 'ai.activity.export'],
  ['code_', 'ai.activity.code'],
  ['capability_', 'ai.activity.catalog'],
]

function isApproval(questions: Question[]): boolean {
  return questions.some(
    (question) =>
      String(question.kind || '') === 'approval' ||
      String(question.id || '') === 'approval' ||
      (question.options || []).some(
        (option) => typeof option !== 'string' && String(option.value || '') === 'approve',
      ),
  )
}

function progressNote(progress: ToolProgress | undefined): Omit<Activity, 'key'> {
  if (!progress) return {}
  const stage = progress.stage && progress.stage !== 'stdout' ? progress.stage : ''
  const note = [stage, progress.note].filter(Boolean).join(' · ')
  return {
    ...(note ? { note } : {}),
    ...(typeof progress.done === 'number' ? { done: progress.done } : {}),
    ...(typeof progress.total === 'number' ? { total: progress.total } : {}),
  }
}

export function artifactActivity(kind: string): Activity {
  return { key: ARTIFACT_ACTIVITY[String(kind || '')] || 'ai.activity.artifact' }
}

export function toolActivity(
  name: string,
  input: Record<string, unknown> = {},
  progress?: ToolProgress,
): Activity {
  return { ...toolActivityBase(name, input), ...progressNote(progress) }
}

function toolActivityBase(name: string, input: Record<string, unknown> = {}): Activity {
  if (name === 'present_artifact') {
    const artifact = input.artifact as { kind?: unknown } | undefined
    return artifactActivity(String(artifact?.kind ?? input.kind ?? ''))
  }
  const exact = TOOL_ACTIVITY[name]
  if (exact) return { key: exact }
  for (const [prefix, key] of TOOL_PREFIX_ACTIVITY) {
    if (name.startsWith(prefix)) return { key }
  }
  return { key: 'ai.activity.tool', params: { tool: name || '…' } }
}

function draftActivity(draft: { tool: string; kind?: string }): Activity {
  if (draft.tool === 'present_artifact' && draft.kind) return artifactActivity(draft.kind)
  return toolActivityBase(draft.tool)
}

function waitingActivity(block: ToolBlock | undefined): Activity {
  const questions = (block?.questions || []) as Question[]
  return { key: isApproval(questions) ? 'ai.activity.waitingApproval' : 'ai.activity.waitingAnswer' }
}

/** The line for one assistant item, or null once it has nothing left to do. */
export function activityForItem(item: AssistantItem): Activity | null {
  if (item.status === 'done' || item.status === 'error' || item.status === 'interrupted') return null
  if (item.status === 'paused') {
    if (item.stopped) return null
    const pending = [...item.blocks]
      .reverse()
      .find((block): block is ToolBlock => block.type === 'tool' && Boolean(block.pending))
    return waitingActivity(pending)
  }
  if (item.draft) return draftActivity(item.draft)
  const pending = [...item.blocks]
    .reverse()
    .find((block): block is ToolBlock => block.type === 'tool' && Boolean(block.pending))
  if (pending) return waitingActivity(pending)
  const last = item.blocks[item.blocks.length - 1]
  if (!last) return { key: 'ai.activity.thinking' }
  if (last.type === 'tool') {
    if (last.status === 'running') return toolActivity(last.name, last.input, last.progress)
    // A finished tool means the model is reading its result: the next step is the model's.
    return { key: 'ai.activity.thinking' }
  }
  if (last.type === 'text') return { key: 'ai.activity.writing' }
  return { key: 'ai.activity.thinking' }
}

/** The work of the newest live turn; a finished transcript has none. */
export function activeActivity(items: Item[]): Activity | null {
  for (let index = items.length - 1; index >= 0; index -= 1) {
    const item = items[index]
    if (item.kind !== 'assistant') continue
    if (item.status === 'running' || item.status === 'paused') return activityForItem(item)
  }
  return null
}

/** The activity's words, for a status line or an indicator. */
export function activityLabel(activity: Activity | null): string {
  if (!activity) return t('ai.activity.thinking')
  return t(activity.key, activity.params)
}
