/* The panel's own transcript model.
 *
 * The server stores rows (one user row, one assistant row per provider round) and emits a turn as
 * named events. The panel shows ONE bubble per turn, so it keeps its own blocks and folds both
 * sources into the same shape here. Everything below is data: no DOM, no fetch.
 */
import type { ThreadMessageLike, ToolCallMessagePart } from '@assistant-ui/react'

export type Block =
  | { type: 'text'; text: string }
  | { type: 'thinking'; text: string }
  | {
      type: 'tool'
      id: string
      name: string
      input: Record<string, unknown>
      status: 'running' | 'done' | 'failed'
      result?: unknown
      startedAt: number
      endedAt?: number
      questions?: unknown[]
      pending?: boolean
      progress?: ToolProgress
      //: The pending call the answer is addressed to. The card's block keeps the model's tool-call
      //: id (that is the id its tool_result carries), while the answer names the interrupted call.
      pendingId?: string
    }
  | { type: 'plan'; steps: PlanStep[] }
  | { type: 'artifact'; artifact: Artifact }
  | { type: 'note'; text: string }
  | { type: 'error'; text: string }

export type PlanStep = { title?: string; status?: string }
export type ToolProgress = {
  stage?: string
  done?: number
  total?: number
  note?: string
}
export type Artifact = {
  id?: string
  kind?: string
  title?: string
  summary?: string
  payload?: Record<string, unknown>
  [key: string]: unknown
}

export type Item =
  | {
      kind: 'user'
      id: string
      text: string
      files: string[]
      monitorEvent?: string
    }
  | {
      kind: 'assistant'
      id: string
      turnId: string
      blocks: Block[]
      status: 'running' | 'paused' | 'done' | 'error' | 'interrupted'
      error?: string
      usage?: Record<string, number>
      contextWindow?: number
      stopReason?: string
      startedAt: number
      settledAt?: number
      stopped?: boolean
      //: The tool call the model is still writing (its arguments are not complete yet). Cleared
      //: by the tool_start that follows, so it never competes with the real block.
      draft?: { tool: string; kind?: string }
    }

export type Conversation = {
  id: string
  title?: string
  updated_at?: string
  created_at?: string
  pinned?: boolean
  archived?: boolean
  provider?: string
  model?: string
  mode?: string
  /** The external agent this conversation runs on, and the scope it was last sent with. */
  runtime?: string
  scope?: string
/** The working folder's public identity: a label and a kind, never its absolute path. */
  workspace_label?: string
  workspace_kind?: string
}

/** One `@` reference the composer carries into the next turn. */
export type Reference = { kind: string; id: string; label?: string }

export type StoredMessage = {
  id: string
  role: string
  /** The row's position in the conversation; a page cursor, never content. */
  seq?: number
  turn_id?: string
  status?: string
  blocks?: Record<string, unknown>[]
  meta?: Record<string, unknown>
  usage?: Record<string, number>
  created_at?: string
}

export type PendingQuestion = {
  id: string
  call_id?: string
  turn_id?: string
  message_id?: string
  conversation_id?: string
  conversation_title?: string
  questions: Question[]
}

export type Question = {
  id: string
  header?: string
  question: string
  options?: (string | { label: string; value?: string; description?: string })[]
  allow_custom?: boolean
  detail?: string
  kind?: string
  preview?: unknown
  multi_select?: boolean
}

export function isAssistant(item: Item): item is Extract<Item, { kind: 'assistant' }> {
  return item.kind === 'assistant'
}

/** A block stream as one assistant bubble. The caller keeps the same id for the whole turn. */
export function assistantItem(id: string, turnId = ''): Extract<Item, { kind: 'assistant' }> {
  return {
    kind: 'assistant',
    id,
    turnId,
    blocks: [],
    status: 'running',
    startedAt: Date.now(),
  }
}

/** One live event folded into the turn it belongs to. */
export function applyEvent(item: Extract<Item, { kind: 'assistant' }>, event: Record<string, unknown>) {
  const type = String(event.type || '')
  // A draft names work that is still being written; anything else is that work arriving (or the
  // model moving on), so the draft stops being the truth at the next event.
  if (type !== 'tool_draft' && type !== 'usage') item.draft = undefined
  if (type === 'tool_draft') {
    const tool = String(event.tool || '')
    if (!tool) return
    const kind = String(event.kind || '')
    item.draft = { tool, ...(kind ? { kind } : {}) }
    return
  }
  if (type === 'text') {
    const text = String(event.text || '')
    if (!text) return
    const last = item.blocks[item.blocks.length - 1]
    if (last?.type === 'text') last.text += text
    else item.blocks.push({ type: 'text', text })
    return
  }
  if (type === 'thinking') {
    const text = String(event.text || '')
    if (!text) return
    const last = item.blocks[item.blocks.length - 1]
    if (last?.type === 'thinking') last.text += text
    else item.blocks.push({ type: 'thinking', text })
    return
  }
  if (type === 'tool_start') {
    const id = String(event.id || '')
    if (id && item.blocks.some((block) => block.type === 'tool' && block.id === id)) return
    item.blocks.push({
      type: 'tool',
      id,
      name: String(event.name || ''),
      input: (event.arguments as Record<string, unknown>) || {},
      status: 'running',
      startedAt: Date.now(),
    })
    return
  }
  if (type === 'tool_result') {
    const id = String(event.id || '')
    const block = item.blocks.find((row) => row.type === 'tool' && row.id === id)
    if (!block || block.type !== 'tool') return
    block.status = event.ok === false ? 'failed' : 'done'
    block.result = event.ok === false ? event.error : event.result
    // The result is the answer. A card answered in another tab used to keep `pending` and stay
    // interactive here, because only the local answer() cleared it.
    block.pending = false
    block.endedAt = Date.now()
    return
  }
  if (type === 'tool_progress') {
    const tool = String(event.tool || '')
    // The harness names the tool; the ACP runtime names the call id. Both identify the same
    // running card, and a name-only match dropped every external agent's progress line.
    const block = [...item.blocks]
      .reverse()
      .find(
        (row): row is Extract<Block, { type: 'tool' }> =>
          row.type === 'tool' && (row.id === tool || row.name === tool) && row.status === 'running',
      )
    if (!block) return
    block.progress = {
      stage: String(event.stage || '') || undefined,
      done: typeof event.done === 'number' ? event.done : undefined,
      total: typeof event.total === 'number' ? event.total : undefined,
      note: String(event.note || '') || undefined,
    }
    return
  }
  if (type === 'question') {
    const callId = String(event.call_id || event.question_id || '')
    const toolCallId = String(event.tool_call_id || '')
    const questions = (event.questions as Question[]) || []
    // The tool call that asked is already on the transcript: the engine streams its tool_start
    // first, and the interrupt names its own pending call. Attaching the card to that block keeps
    // ONE card, and keeps the id the answered tool_result will arrive under.
    let block = toolCallId
      ? item.blocks.find((row) => row.type === 'tool' && row.id === toolCallId)
      : undefined
    if (!block) block = item.blocks.find((row) => row.type === 'tool' && row.id === callId)
    if (!block) {
      block = item.blocks.find(
        (row) =>
          row.type === 'tool' &&
          !row.result &&
          !row.pending &&
          (row.name === 'ask_user_question' || row.name === 'request_approval'),
      )
    }
    if (!block || block.type !== 'tool') {
      block = {
        type: 'tool',
        id: callId,
        name: 'ask_user_question',
        input: { questions },
        status: 'running',
        startedAt: Date.now(),
      }
      item.blocks.push(block)
    }
    block.questions = questions
    block.pending = true
    block.pendingId = callId
    block.status = 'running'
    item.status = 'paused'
    return
  }
  if (type === 'plan') {
    const steps = (event.steps as PlanStep[]) || []
    const block = [...item.blocks]
      .reverse()
      .find((row): row is Extract<Block, { type: 'tool' }> => row.type === 'tool' && row.name === 'update_plan')
    if (block) {
      block.result = { steps }
      block.status = 'done'
      block.endedAt = Date.now()
      return
    }
    // An external agent (ACP) proposes a plan without calling our update_plan tool. The plan card
    // is a tool card, so synthesize the block the registered PlanToolUI already knows; a separate
    // `plan` block would be ignored by toThreadMessage (and vanish on reload).
    item.blocks.push({
      type: 'tool',
      id: `plan-${item.blocks.length}`,
      name: 'update_plan',
      input: { steps },
      status: 'done',
      startedAt: Date.now(),
      endedAt: Date.now(),
      result: { steps },
    })
    return
  }
  if (type === 'artifact') {
    const artifact = (event.artifact as Artifact) || {}
    const block = [...item.blocks]
      .reverse()
      .find((row): row is Extract<Block, { type: 'tool' }> => row.type === 'tool' && row.name === 'present_artifact')
    if (block) {
      block.result = { artifact }
      block.status = 'done'
      block.endedAt = Date.now()
    }
    return
  }
  if (type === 'usage') {
    item.usage = (event.usage as Record<string, number>) || {}
    item.contextWindow = Number(item.usage.context_window || 0) || undefined
    return
  }
  if (type === 'paused') {
    item.status = 'paused'
    if (String(event.reason || '') === 'stopped') {
      item.stopped = true
      item.settledAt = Date.now()
    }
    return
  }
  if (type === 'done') {
    item.status = 'done'
    item.stopReason = String(event.stop_reason || 'stop')
    item.settledAt = Date.now()
    return
  }
  if (type === 'error') {
    item.status = 'error'
    item.error = String(event.error || event.message || '')
    item.settledAt = Date.now()
    return
  }
  if (type === 'note') {
    item.blocks.push({ type: 'note', text: String(event.text || '') })
  }
}

/** A turn that ended without an ending event: say so instead of leaving a half answer looking whole. */
export function cutStream(item: Extract<Item, { kind: 'assistant' }>) {
  if (item.status !== 'running') return
  item.status = 'interrupted'
  item.settledAt = Date.now()
}

/** Stored rows folded into the same items the live turn produces. */
export function fromStored(messages: StoredMessage[]): Item[] {
  const items: Item[] = []
  const turns = new Map<string, Extract<Item, { kind: 'assistant' }>>()
  //: Results are matched per TURN, not per message: a paused turn's answer arrives in the
  //: continuation message, and the tool call it answers is in the message that asked.
  const turnResults = new Map<string, Map<string, { content: unknown; is_error?: boolean }>>()
  for (const message of messages) {
    if (message.role === 'user') {
      const blocks = message.blocks || []
      const text = blocks
        .filter((block) => block.type === 'text')
        .map((block) => String(block.text || ''))
        .join('')
      // The engine writes an attachment as its own block (`{name, file_id, image, text}`) in the
      // turn's user row; an older shape kept the names in `meta.attachments`. Read both, or a
      // reloaded turn looks like it was sent without the file the model received.
      const blockFiles = blocks
        .filter((block) => !block.type && typeof block.name === 'string')
        .map((block) => String(block.name || ''))
      const metaFiles = ((message.meta?.attachments as { name?: string }[]) || []).map((file) =>
        String(file.name || ''),
      )
      const files = [...blockFiles, ...metaFiles].filter(Boolean)
      items.push({
        kind: 'user',
        id: String(message.id),
        text,
        files: [...new Set(files)],
        monitorEvent: String(message.meta?.monitor_event || ''),
      })
      continue
    }
    if (message.role !== 'assistant') continue
    const turnId = String(message.turn_id || message.meta?.turn_id || message.id)
    let turn = turns.get(turnId)
    if (!turn) {
      turn = assistantItem(String(message.id), turnId)
      const started = Date.parse(String(message.created_at || ''))
      if (Number.isFinite(started)) turn.startedAt = started
      turns.set(turnId, turn)
      items.push(turn)
    }
    const written = Date.parse(String(message.created_at || ''))
    if (Number.isFinite(written)) turn.settledAt = written
    let results = turnResults.get(turnId)
    if (!results) {
      results = new Map()
      turnResults.set(turnId, results)
    }
    for (const block of message.blocks || []) {
      if (block.type === 'tool_result') {
        results.set(String(block.tool_use_id || ''), {
          content: block.content,
          is_error: Boolean(block.is_error),
        })
      }
    }
    for (const block of message.blocks || []) {
      const type = String(block.type || '')
      if (type === 'text') {
        const text = String(block.text || '')
        if (!text) continue
        const last = turn.blocks[turn.blocks.length - 1]
        if (last?.type === 'text') last.text += text
        else turn.blocks.push({ type: 'text', text })
      } else if (type === 'thinking') {
        const text = String(block.thinking || block.text || '')
        if (!text) continue
        const last = turn.blocks[turn.blocks.length - 1]
        if (last?.type === 'thinking') last.text += text
        else turn.blocks.push({ type: 'thinking', text })
      } else if (type === 'tool_use') {
        const id = String(block.id || '')
        const name = String(block.name || '')
        const input = (block.input as Record<string, unknown>) || {}
        const questions = (input as { questions?: Question[] }).questions
        // Transcripts written before the asking call and its card were one block hold both: the
        // model's call (no questions) and the synthesized card (with questions). Fold the second
        // into the first so an old chat shows one card and its answer lands on that card.
        const asking =
          questions && name === 'ask_user_question'
            ? ([...turn.blocks]
                .reverse()
                .find(
                  (entry) =>
                    entry.type === 'tool' &&
                    entry.name === 'ask_user_question' &&
                    !entry.questions &&
                    entry.result === undefined,
                ) as Extract<Block, { type: 'tool' }> | undefined)
            : undefined
        if (asking) {
          asking.questions = questions
          asking.pendingId = id
          continue
        }
        turn.blocks.push({
          type: 'tool',
          id,
          name,
          input,
          status: 'done',
          startedAt: 0,
          endedAt: 0,
          ...(questions ? { questions } : {}),
          ...(block.pending_id ? { pendingId: String(block.pending_id) } : {}),
        })
      } else if (type === 'plan') {
        const steps = (block.steps as PlanStep[]) || []
        // A harness plan also has a tool_use row; fold the steps into that card instead of drawing a
        // second one. An ACP plan has no tool_use, so synthesize the card the panel can render.
        const plan = [...turn.blocks]
          .reverse()
          .find(
            (entry): entry is Extract<Block, { type: 'tool' }> =>
              entry.type === 'tool' && entry.name === 'update_plan',
          )
        if (plan) {
          plan.result = { steps }
          plan.status = 'done'
        } else {
          turn.blocks.push({
            type: 'tool',
            id: `plan-${message.id}-${turn.blocks.length}`,
            name: 'update_plan',
            input: { steps },
            status: 'done',
            startedAt: 0,
            endedAt: 0,
            result: { steps },
          })
        }
      } else if (type === 'note') {
        turn.blocks.push({ type: 'note', text: String(block.text || '') })
      }
    }
    // A row left `interrupted` (the process died mid-turn, or boot recovery settled it) is not a
    // running one: reading it as running kept the panel's spinner up forever.
    const rawStatus = String(message.status || '')
    turn.status = rawStatus === 'streaming' ? 'running' : rawStatus === 'interrupted' ? 'interrupted' : 'done'
    // A stored failure block is the turn's ERROR, not a paragraph: as text it lost the error card
    // the live event had drawn, and a reader could not tell a provider refusal from an answer.
    const storedError = String(
      (message.blocks || [])
        .filter((block) => block.type === 'error')
        .map((block) => String(block.text || ''))
        .join(''),
    )
    const error = String(message.meta?.error || '') || storedError
    if (error) {
      turn.status = 'error'
      turn.error = error
    }
    const stopReason = String(message.meta?.stop_reason || '')
    if (stopReason) turn.stopReason = stopReason
    if (stopReason === 'stopped') {
      // A stopped turn is not a failed one: keep the receipt's own word after a reload.
      turn.stopped = true
      turn.status = 'paused'
    }
    if (message.usage || message.meta?.usage) {
      turn.usage = (message.usage || message.meta?.usage) as Record<string, number>
    }
  }
  // One tool_result row belongs to the tool call that asked, wherever the turn stored it.
  for (const [turnId, results] of turnResults) {
    const turn = turns.get(turnId)
    if (!turn) continue
    for (const block of turn.blocks) {
      if (block.type !== 'tool' || block.result !== undefined) continue
      const result = results.get(block.id)
      if (!result) continue
      block.status = result.is_error ? 'failed' : 'done'
      block.result = result.content
    }
  }
  return items
}

function isDenyOption(value: string): boolean {
  const text = value.trim().toLowerCase()
  return ['reject', 'deny', 'denied', 'no', '拒绝', '不允许'].includes(text)
}

/** What an answered approval decided, from the live payload or the stored tool result.
 *
 * The live block stores `{approved: boolean}`; the transcript stores the tool's own JSON string
 * (`{"approved": false}`). Once the card is answered the `approval` part is gone, so this is the
 * only fact left — without it a denial rendered as a green "Finished".
 */
export function approvalDecision(result: unknown): boolean | undefined {
  let value = result
  if (typeof value === 'string') {
    try {
      value = JSON.parse(value)
    } catch {
      return undefined
    }
  }
  if (value && typeof value === 'object' && 'approved' in value) {
    const approved = (value as { approved?: unknown }).approved
    return typeof approved === 'boolean' ? approved : undefined
  }
  return undefined
}

function approvalFor(  block: Extract<Block, { type: 'tool' }>,
): NonNullable<ToolCallMessagePart['approval']> | undefined {
  if (!block.pending || !block.questions?.length) return undefined
  const questions = block.questions as Question[]
  // The answer names the call the engine paused on, not the model's tool-call id the block was
  // created under; the two only agree when the engine had no tool_start to attach to.
  const answerId = block.pendingId || String(questions[0]?.id || '') || block.id
  const isApproval = questions.some(
    (question) =>
      String(question.kind || '') === 'approval' ||
      String(question.id || '') === 'approval' ||
      (question.options || []).some((option) => typeof option !== 'string' && option.value === 'approve'),
  )
  if (isApproval) {
    const first = questions[0]
    return {
      id: answerId,
      prompt: String(first?.question || ''),
      allowFreeform: Boolean(first?.allow_custom),
      dismissible: false,
      options: (first?.options || [])
        .map((option) =>
          typeof option === 'string'
            ? { id: option, label: option, kind: isDenyOption(option) ? 'reject-once' : 'allow-once' }
            : {
                id: String(option.value ?? option.label),
                label: option.label,
                kind: isDenyOption(String(option.value ?? option.label)) ? 'reject-once' : 'allow-once',
              },
        )
        .filter((option) => option.id),
    }
  }
  return {
    id: answerId,
    prompt: questions[0]?.question || '',
    display: 'questions',
    allowFreeform: true,
    dismissible: false,
    questions: questions.map((question) => ({
      id: String(question.id),
      prompt: String(question.question || ''),
      header: String(question.header || '') || undefined,
      options: (question.options || [])
        .map((option) =>
          typeof option === 'string' ? { id: option, label: option } : { id: String(option.value ?? option.label), label: option.label },
        )
        .filter((option) => option.id),
      multiple: Boolean(question.multi_select),
      allowFreeform: question.allow_custom !== false,
    })),
  }
}

/** The panel's items as the runtime's parts; the library renders them, we do not. */
export function toThreadMessage(item: Item): ThreadMessageLike {
  if (item.kind === 'user') {
    return {
      id: item.id,
      role: 'user',
      content: [{ type: 'text', text: item.text }],
      attachments: item.files.map((name, index) => ({
        id: `${item.id}-file-${index}`,
        type: 'document',
        name,
        status: { type: 'complete' as const },
        content: [],
      })),
    } as ThreadMessageLike
  }
  const content: unknown[] = []
  for (const block of item.blocks) {
    if (block.type === 'text') content.push({ type: 'text', text: block.text })
    else if (block.type === 'thinking') content.push({ type: 'reasoning', text: block.text })
    else if (block.type === 'error') {
      content.push({ type: 'text', text: block.text })
    } else if (block.type === 'note') {
      content.push({ type: 'text', text: block.text })
    } else if (block.type === 'tool') {
      content.push({
        type: 'tool-call',
        toolCallId: block.id || `tool-${content.length}`,
        toolName: block.name,
        args: block.input,
        argsText: JSON.stringify(block.input),
        result: block.result,
        isError: block.status === 'failed',
        approval: approvalFor(block),
        progress: block.progress,
      })
    }
  }
  const status =
    item.status === 'running'
      ? ({ type: 'running' } as const)
      : item.status === 'error' || item.status === 'interrupted'
        ? ({
            type: 'incomplete',
            reason: 'error',
            error: item.error || (item.status === 'interrupted' ? 'interrupted' : 'error'),
          } as const)
        : ({ type: 'complete', reason: 'stop' } as const)
  return { id: item.id, role: 'assistant', content, status } as ThreadMessageLike
}
