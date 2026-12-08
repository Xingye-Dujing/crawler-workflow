/* One conversation's live state, shared by the sidebar, the thread and the composer.
 *
 * The runtime is an external store: this hook owns the message list, the event reducer and the
 * stream, and assistant-ui only renders it. That is what lets one turn stay ONE bubble across
 * provider rounds, tool calls, a pause and a reload.
 */
import { useCallback, useEffect, useRef, useState } from 'react'

import { ApiError, json, post, streamGet, streamPost, type WireEvent } from './api'
import { useShell } from './DockFrame'
import { t } from './i18n'
import { loadPrefs, modelFor, savePrefs, setKey } from './prefs'
import {
  applyEvent,
  assistantItem,
  cutStream,
  fromStored,
  type Conversation,
  type Artifact,
  type Item,
  type PendingQuestion,
  type Question,
  type Reference,
} from './model'

/** The draft key of the blank chat. A real id, not `''`, because the runtime compares ids. */
export const NEW_CHAT_ID = '__cixi_new_chat__'

export type Provider = {
  id: string
  label_key?: string
  notes_key?: string
  label?: string
  notes?: string
  requires_key?: boolean
  local_only?: boolean
  /** The gateway publishes this catalogue itself; the panel refreshes it after the first paint. */
  public_models?: boolean
  capabilities?: string[]
  models?: { id: string; label?: string; label_key?: string; capabilities?: string[] }[]
}

export type Runtime = {
  id: string
  label_key?: string
  notes_key?: string
  available?: boolean
  version?: string
  path?: string
  why_not_key?: string
  why_not_text?: string
  local_available?: boolean
  scopes?: string[]
}

export type Skill = { id: string; name?: string; name_key?: string; description?: string; local_only?: boolean }

/** A decision the server is waiting on: the durable card plus what the tray needs. */
export type PendingDecision = {
  callId: string
  toolCallId?: string
  questions: Question[]
}

/** A message typed while a turn is running; it is sent when that turn ends. */
export type QueuedMessage = {
  id: string
  conversation: string
  text: string
  files: { id: string; name: string }[]
  /** The @ references and quoted selection belong to THIS typed message, not to the next one. */
  references: Reference[]
  quote: string
  /** The brain that was chosen when it was typed; changing the picker while it waits must not
   *  silently send it to another provider/model. */
  config: ComposerConfig
  /** Runs once the turn actually starts — a monitor's delivery is acknowledged only then. */
  after?: () => void
}

/** Whether the chosen model declares a chain of thought. The catalogue answers per model when it
 *  can (a local daemon and a live gateway both publish it); the provider row is the fallback for a
 *  catalogue that predates per-model capabilities. */
export function thinkingCapable(provider: Provider | undefined, model: string): boolean {
  const declared = provider?.models?.find((row) => row.id === model)?.capabilities
  const capabilities = declared?.length ? declared : provider?.capabilities || []
  return capabilities.includes('thinking')
}

export type WorkspaceState = {
  /** Absent for a conversation: its folder is named by `label`, never by a disk path. */
  folder?: string
  folder_name?: string
  configured?: boolean
  exists?: boolean
  capability?: string
  conversation_id?: string
  workspace_kind?: string
  label?: string
  group?: string
}

export type Bootstrap = {
  /** The signed-in account `/bootstrap` answered for; a conversation id is only meaningful there. */
  account?: string
  providers?: Provider[]
  /** External agents a turn may run on; each carries its own availability answer. */
  runtimes?: Runtime[]
  default_provider?: string
  skills?: Skill[]
  tools?: { name: string; description?: string }[]
  context_sources?: string[]
  /** The artifact kinds the server can describe; a card asks this instead of keeping a list. */
  preview_kinds?: string[]
  conversations?: Conversation[]
  settings?: Record<string, unknown>
  /** The host's capability answer: `cloud` is the server's verdict, not the page's guess. */
  runtime?: { cloud?: boolean; [key: string]: unknown }
  workspace?: WorkspaceState
}

type ComposerConfig = {
  provider: string
  model: string
  skills: string[]
  thinking: boolean
  search: boolean
  localOnly: boolean
  mode: 'build' | 'plan'
  /** An external agent (opencode/codebuddy) runs the turn; ``scope`` is the owner's permission. */
  runtime: string
  scope: string
}

type ConversationPayload = {
  conversation?: Conversation
  messages?: Parameters<typeof fromStored>[0]
  has_earlier?: boolean
  pending_questions?: PendingQuestion[]
  active_turn?: { id?: string }
}

/** One page of a long transcript; the newest page is what opening a conversation loads. */
const MESSAGE_PAGE = 200

function clone(item: Extract<Item, { kind: 'assistant' }>): Extract<Item, { kind: 'assistant' }> {
  return {
    ...item,
    blocks: item.blocks.map((block) => ({ ...block })),
  }
}

export function useAiSession() {
  const shell = useShell()
  const [bootstrap, setBootstrap] = useState<Bootstrap | null>(null)
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [activeId, setActiveId] = useState('')
  const [items, setItems] = useState<Item[]>([])
  const [running, setRunning] = useState(false)
  //: True only between the reader's 停止 and the turn's end — the label must say 停止 while the
  //: turn streams, and 正在停止 only while a stop is actually in flight.
  const [stopping, setStopping] = useState(false)
  const [loading, setLoading] = useState(true)
  const [hasEarlier, setHasEarlier] = useState(false)
  const [loadingEarlier, setLoadingEarlier] = useState(false)
  const [error, setError] = useState('')
  const [references, setReferences] = useState<Reference[]>([])
  //: The composer's `@` rows and quote belong to the conversation they were attached in.
  const draftContexts = useRef(new Map<string, { references: Reference[]; quote: string }>())
  const [pending, setPending] = useState<PendingDecision[]>([])
  const [otherPending, setOtherPending] = useState<PendingQuestion[]>([])
  const [queued, setQueued] = useState<QueuedMessage[]>([])
  const [queueHold, setQueueHold] = useState(false)
  //: Which conversation the reader stopped; switching away must not lose that "do not send next".
  const queueHoldFor = useRef('')
  const [quote, setQuote] = useState<string>('')
  //: A saved provider key is browser-local; the composer's missing-key chip must hear about it.
  const [keysVersion, setKeysVersion] = useState(0)
  const [config, setConfig] = useState<ComposerConfig>(() => {
    const prefs = loadPrefs()
    return {
      provider: prefs.provider,
      model: prefs.models[prefs.provider] || '',
      skills: prefs.skills,
      thinking: prefs.thinking,
      search: prefs.search,
      localOnly: prefs.localOnly,
      mode: 'build',
      runtime: prefs.runtime,
      scope: prefs.runtimeScope || 'read',
    }
  })
  /** The chosen runtime's own model list, asked once per pick (it starts the CLI to read it). */
  const [runtimeModels, setRuntimeModels] = useState<{
    runtime: string
    models: { id: string; label?: string }[]
    current?: string
    error?: string
    loading?: boolean
  } | null>(null)

  const activeRef = useRef('')
  const referencesRef = useRef<Reference[]>([])
  const quoteRef = useRef('')
  const itemsRef = useRef<Item[]>([])
  const runningRef = useRef(false)
  const pendingRef = useRef<PendingDecision[]>([])
  const bootstrapRef = useRef<Bootstrap | null>(null)
  const configRef = useRef(config)
  const abortRef = useRef<AbortController | null>(null)
  const loadedRef = useRef(false)
  //: A composer choice (or a reopened conversation) made before /bootstrap answered must survive
  //: that answer; the stored preferences are only the starting point, not an override.
  const configTouched = useRef(false)
  //: The oldest row the reader holds, and the guard that keeps two scroll events from racing.
  const earliestSeq = useRef(0)
  const loadingEarlierRef = useRef(false)
  //: The trace conversation this page is following, if any. A send/stop cancels the poll loop.
  const followRef = useRef('')
  //: One conversation is created for a blank chat even if two sends reach the await together.
  const ensureInFlight = useRef<Promise<string> | null>(null)
  //: True from the click until the turn is actually running; a second click queues instead of
  //: minting a second conversation.
  const sendingRef = useRef(false)
  //: Only the newest conversation-list answer may paint: a slow refresh that lands after a
  //: rename, move or delete would put the old row back.
  const refreshSeq = useRef(0)

  activeRef.current = activeId
  referencesRef.current = references
  quoteRef.current = quote
  itemsRef.current = items
  runningRef.current = running
  pendingRef.current = pending
  bootstrapRef.current = bootstrap
  configRef.current = config

  /** Drop this page's stream. The turn itself belongs to the server and keeps running.
   *
   * The two flags are part of "this page has a stream": clearing only the controller left the
   * composer reading `running` forever after a conversation switch (the aborted stream's `finally`
   * no longer owns the controller, so nothing else cleared them), so Enter only ever queued.
   */
  const stopStream = useCallback(() => {
    abortRef.current?.abort()
    abortRef.current = null
    followRef.current = ''
    setRunning(false)
    setStopping(false)
  }, [])

  /** Put the `@` rows and quote the composer holds under the conversation leaving, and paint the
   *  ones the arriving conversation had. Every switch funnels through here, so a reference added in
   *  one chat can never be attached to another. */
  const switchDraftContext = useCallback((from: string, to: string) => {
    draftContexts.current.set(from || NEW_CHAT_ID, {
      references: referencesRef.current.map((row) => ({ ...row })),
      quote: quoteRef.current,
    })
    const held = draftContexts.current.get(to || NEW_CHAT_ID)
    setReferences(held ? held.references.map((row) => ({ ...row })) : [])
    setQuote(held?.quote || '')
  }, [])

  /** A sent message consumed the composer's context; returning to that chat must not restore it. */
  const forgetDraftContext = useCallback((key: string) => {
    draftContexts.current.delete(key || NEW_CHAT_ID)
    setReferences([])
    setQuote('')
  }, [])

  /** A blank transcript whose next send creates a conversation. Also the way out of a row this
   *  page can no longer read (a conversation deleted in another window). */
  const newChat = useCallback(() => {
    switchDraftContext(activeRef.current, '')
    stopStream()
    setActiveId('')
    activeRef.current = ''
    savePrefs({ conversation: '' })
    setItems([])
    setPending([])
    setQueueHold(false)
    setError('')
    setHasEarlier(false)
    earliestSeq.current = 0
    setLoading(false)
  }, [stopStream, switchDraftContext])

  const patchAssistant = useCallback((id: string, change: (item: Extract<Item, { kind: 'assistant' }>) => void) => {
    setItems((previous) =>
      previous.map((item) => {
        if (item.kind !== 'assistant' || item.id !== id) return item
        const next = clone(item)
        change(next)
        return next
      }),
    )
  }, [])

  const refreshConversations = useCallback(async () => {
    const seq = ++refreshSeq.current
    try {
      const payload = await json<{ conversations?: Conversation[] }>('/conversations?limit=500')
      if (seq !== refreshSeq.current) return
      setConversations(payload.conversations || [])
    } catch {
      // a list refresh is a convenience; the open conversation stays usable
    }
  }, [])

  /** Replace one row in place after a write answered with the updated conversation.
   *
   * The workspace binding answered this way so the sidebar moves the chat even when the list
   * refresh that follows fails; a positional replace keeps the reader's scroll where it was.
   * The refresh counter is bumped first: a list read that started earlier must not land on top
   * of this row and put the chat back in the folder it just left.
   */
  const mergeConversation = useCallback((conversation: Conversation) => {
    refreshSeq.current += 1
    setConversations((previous) =>
      previous.map((row) => (row.id === conversation.id ? { ...row, ...conversation } : row)),
    )
  }, [])

  /** Cards waiting in conversations the reader is not looking at: the header badge's source. */
  const refreshPending = useCallback(async () => {
    try {
      const payload = await json<{ pending?: PendingQuestion[] }>('/pending')
      setOtherPending(
        (payload.pending || []).filter(
          (row) => row.conversation_id && row.conversation_id !== activeRef.current,
        ),
      )
    } catch {
      // the badge is a convenience; a failed poll keeps the last answer
    }
  }, [])

  useEffect(() => {
    // A closed dock keeps its React tree mounted on purpose (a draft and a reattached stream must
    // survive), but a hidden panel must not keep asking the server every twenty seconds.
    if (!shell.visible) return undefined
    void refreshPending()
    const timer = window.setInterval(() => void refreshPending(), 20_000)
    return () => window.clearInterval(timer)
  }, [refreshPending, shell.visible])

  /** The conversation this turn belongs to, creating one only when the composer had none. */
  const ensureConversation = useCallback(
    async (chosen: ComposerConfig = config) => {
      if (activeRef.current) return activeRef.current
      if (ensureInFlight.current) return ensureInFlight.current
      const task = (async () => {
        const created = await post<{ conversation?: Conversation }>('/conversations', {
          provider: chosen.provider,
          model: chosen.model,
          skills: chosen.skills,
          mode: chosen.mode,
        })
        const id = String(created.conversation?.id || '')
        if (!id) throw new Error('conversation failed')
        setActiveId(id)
        activeRef.current = id
        savePrefs({ conversation: id })
        if (created.conversation) {
          setConversations((previous) => [created.conversation as Conversation, ...previous])
        }
        return id
      })()
      ensureInFlight.current = task
      try {
        return await task
      } finally {
        if (ensureInFlight.current === task) ensureInFlight.current = null
      }
    },
    [config],
  )

  /** A provider's own live catalogue replaces the static row (a daemon, or a public gateway list). */
  const loadModels = useCallback(async (providerId: string): Promise<boolean> => {
    try {
      const payload = await json<{ models?: Provider['models'] }>(`/providers/${encodeURIComponent(providerId)}/models`)
      const models = payload.models || []
      if (!models.length) return false
      setBootstrap((previous) => {
        if (!previous) return previous
        return {
          ...previous,
          providers: (previous.providers || []).map((row) =>
            row.id === providerId ? { ...row, models } : row,
          ),
        }
      })
      // The chosen model may be one the static row named and this list does not: a <select> whose
      // value is missing shows blank and the next send names a model that is gone.
      setConfig((previous) =>
        previous.provider === providerId ? { ...previous, model: modelFor(models, previous.model) } : previous,
      )
      return true
    } catch {
      // an unavailable daemon keeps the catalog row; the send names the failure
      return false
    }
  }, [])

  /** The runtime's model list: one short ACP session, because the CLI is the only source of it. */
  const loadRuntimeModels = useCallback(async (runtimeId: string, force = false) => {
    if (!runtimeId) {
      setRuntimeModels(null)
      return
    }
    setRuntimeModels((previous) =>
      previous && previous.runtime === runtimeId && previous.loading
        ? previous
        : { runtime: runtimeId, models: [], loading: true },
    )
    const controller = new AbortController()
    const timer = window.setTimeout(() => controller.abort(), 25_000)
    try {
      const query = force ? '?fresh=1' : ''
      const payload = await json<{
        ok?: boolean
        models?: { id: string; label?: string }[]
        current?: string
        error?: string
      }>(`/runtimes/${encodeURIComponent(runtimeId)}/models${query}`, { signal: controller.signal })
      const models = payload.models || []
      setRuntimeModels({
        runtime: runtimeId,
        models,
        current: payload.current || '',
        error: payload.ok === false ? String(payload.error || '') : models.length ? '' : t('ai.runtimeModelsEmpty'),
        loading: false,
      })
    } catch (failure) {
      const aborted = failure instanceof DOMException && failure.name === 'AbortError'
      setRuntimeModels({
        runtime: runtimeId,
        models: [],
        error: aborted ? t('ai.runtimeModelsTimeout') : (failure as Error).message,
        loading: false,
      })
    } finally {
      window.clearTimeout(timer)
    }
  }, [])

  useEffect(() => {
    if (config.runtime) void loadRuntimeModels(config.runtime)
  }, [config.runtime, loadRuntimeModels])

  const applyStream = useCallback(
    (id: string) => (event: WireEvent) => {
      patchAssistant(id, (item) => applyEvent(item, event))
      if (event.type === 'question') {
        const callId = String(event.call_id || event.question_id || '')
        if (callId) {
          const decision: PendingDecision = {
            callId,
            toolCallId: String(event.tool_call_id || '') || undefined,
            questions: (event.questions as Question[]) || [],
          }
          setPending((previous) => [...previous.filter((row) => row.callId !== callId), decision])
        }
      }
      if (event.type === 'tool_result') {
        const id = String(event.id || '')
        setPending((previous) =>
          previous.filter((row) => row.callId !== id && (!row.toolCallId || row.toolCallId !== id)),
        )
      }
      if (event.type === 'done' || event.type === 'error') {
        setPending([])
      }
      if (event.type === 'done' || event.type === 'paused' || event.type === 'error') {
        setRunning(false)
        void refreshConversations()
      }
    },
    [patchAssistant, refreshConversations],
  )

  const startStream = useCallback(
    async (
      path: string,
      body: unknown,
      id: string,
      method: 'post' | 'get' = 'post',
    ): Promise<'ok' | 'failed' | 'aborted'> => {
      stopStream()
      const controller = new AbortController()
      abortRef.current = controller
      setRunning(true)
      try {
        if (method === 'post') await streamPost(path, body, applyStream(id), controller.signal)
        else await streamGet(path, applyStream(id), controller.signal)
        // A reattached stream can end without a terminal event (the turn was killed mid-flight, or
        // its driver was gone): leaving the item `running` showed 助手正在处理 forever. An answer
        // that never said it finished is an interrupted one.
        patchAssistant(id, cutStream)
        return 'ok'
      } catch (failure) {
        if ((failure as Error).name === 'AbortError') return 'aborted'
        patchAssistant(id, (item) => {
          // A failed stream is an ERROR with its reason, not an anonymous interruption: the panel
          // used to cut the stream first and then test for a `running` status that no longer existed.
          if (item.status === 'running') {
            item.status = 'error'
            item.error = (failure as Error).message
            item.settledAt = Date.now()
          } else {
            cutStream(item)
          }
        })
        setError((failure as Error).message)
        return 'failed'
      } finally {
        if (abortRef.current === controller) {
          abortRef.current = null
          setRunning(false)
          setStopping(false)
        }
      }
    },
    [applyStream, patchAssistant, stopStream],
  )

  const openConversation = useCallback(
    async (id: string) => {
      if (!id) return
      stopStream()
      // Keep the row we leave behind: a failed read must put the reader back on it instead of
      // leaving its transcript on screen under the new conversation's id (the next send would then
      // land in a chat whose history is not what the page shows).
      const previous = { id: activeRef.current, items: itemsRef.current, earlier: earliestSeq.current, more: hasEarlier }
      setError('')
      switchDraftContext(previous.id, id)
      setQueueHold(queueHoldFor.current === id)
      setPending([])
      setOtherPending((previous) => previous.filter((row) => row.conversation_id !== id))
      setActiveId(id)
      activeRef.current = id
      savePrefs({ conversation: id })
      // The skeleton, not the previous transcript, while the new page is in flight.
      setItems([])
      setLoading(true)
      setHasEarlier(false)
      earliestSeq.current = 0
      try {
        const payload = await json<ConversationPayload>(
          `/conversations/${encodeURIComponent(id)}?limit=${MESSAGE_PAGE}`,
        )
        // Two quick switches race: a slow answer for the conversation the reader already left must
        // not paint over the one they are looking at (or start its stream).
        if (activeRef.current !== id) return
        const conversation = payload.conversation || { id }
        setHasEarlier(Boolean(payload.has_earlier))
        earliestSeq.current = Number(payload.messages?.[0]?.seq || 0)
        const runtimeIds = new Set((bootstrapRef.current?.runtimes || []).map((row) => row.id))
        const storedProvider = String(conversation.provider || '')
        // A runtime conversation may name its agent in either column (the provider column is the
        // older shape). Reading both keeps the picker on the runtime it actually runs on.
        const storedRuntime = String(conversation.runtime || (runtimeIds.has(storedProvider) ? storedProvider : ''))
        setConfig((previous) => ({
          ...previous,
          mode: conversation.mode === 'plan' ? 'plan' : 'build',
          // The conversation's brain follows the conversation: a transcript reopened on another
          // provider's picker would otherwise answer (and look up a key) for a brain it never used.
          runtime: storedRuntime,
          scope: conversation.scope || previous.scope || 'read',
          provider: storedRuntime ? '' : storedProvider || previous.provider || loadPrefs().provider,
          model: storedRuntime ? conversation.model || '' : conversation.model || previous.model,
        }))
        configTouched.current = true
        setConversations((previous) => {
          const rest = previous.filter((row) => row.id !== id)
          return [conversation, ...rest]
        })
        const stored = fromStored(payload.messages || [])
        const pending = payload.pending_questions || []
        for (const question of pending) {
          const callId = String(question.call_id || question.id || '')
          const item = stored.find((row): row is Extract<Item, { kind: 'assistant' }> => row.kind === 'assistant')
          // The server already knows which assistant row asked (`message_id`); matching by block id
          // alone put an old card on the first bubble when the transcript was folded across turns.
          const asked = stored.find(
            (row): row is Extract<Item, { kind: 'assistant' }> =>
              row.kind === 'assistant' && row.id === String(question.message_id || ''),
          )
          const target = stored.find(
            (row): row is Extract<Item, { kind: 'assistant' }> =>
              row.kind === 'assistant' &&
              row.blocks.some(
                (block) => block.type === 'tool' && (block.id === callId || block.pendingId === callId),
              ),
          )
          const owner = asked || target || item
          if (!owner) continue
          let block = owner.blocks.find(
            (entry) => entry.type === 'tool' && (entry.id === callId || entry.pendingId === callId),
          )
          if (!block || block.type !== 'tool') {
            block = {
              type: 'tool',
              id: callId,
              name: 'ask_user_question',
              input: { questions: question.questions },
              status: 'running',
              startedAt: 0,
            }
            owner.blocks.push(block)
          }
          block.questions = question.questions as Question[]
          block.pending = true
          block.pendingId = callId
        }
        setPending(
          pending
            .map((question) => ({
              callId: String(question.call_id || question.id || ''),
              questions: question.questions as Question[],
            }))
            .filter((row) => row.callId),
        )
        // A reloaded turn must keep its artifact card. The artifact row is the durable object; the
        // stored tool call only carries the proposed payload, so match the two by that payload.
        try {
          const saved = await json<{ artifacts?: Artifact[] }>(`/artifacts?conversation_id=${encodeURIComponent(id)}`)
          for (const artifact of saved.artifacts || []) {
            const key = JSON.stringify(artifact.payload || {})
            for (const item of stored) {
              if (item.kind !== 'assistant') continue
              const block = item.blocks.find(
                (entry) => entry.type === 'tool' && entry.name === 'present_artifact' && entry.result === undefined,
              )
              if (!block || block.type !== 'tool') continue
              const proposed =
                (block.input as { artifact?: { payload?: unknown }; payload?: unknown }).artifact?.payload ??
                (block.input as { payload?: unknown }).payload
              if (JSON.stringify(proposed || {}) !== key) continue
              block.result = { artifact }
              block.status = 'done'
              break
            }
          }
        } catch {
          // an artifact list that cannot be read leaves the proposal card's payload copy usable
        }
        // The artifact fetch is a second round trip: a switch made during it must not be painted
        // over with this conversation's older transcript.
        if (activeRef.current !== id) return
        setItems(stored)
        const active = payload.active_turn?.id ? String(payload.active_turn.id) : ''
        if (active) {
          const turn = stored.find(
            (row): row is Extract<Item, { kind: 'assistant' }> =>
              row.kind === 'assistant' && row.turnId === active,
          )
          const id2 = turn?.id || `turn-${active}`
          if (!turn) {
            const fresh = assistantItem(id2, active)
            setItems((previous) => [...previous, fresh])
          } else {
            patchAssistant(id2, (entry) => {
              entry.blocks = []
              entry.status = 'running'
            })
          }
          // The reattach is a live stream, not part of loading this conversation: awaiting it here
          // keeps the thread list in its "switching" state for as long as the turn streams.
          void startStream(`/turns/${encodeURIComponent(active)}/events?after=0`, undefined, id2, 'get')
        }
      } catch (failure) {
        if (failure instanceof ApiError && failure.status === 404) {
          // The row is gone (deleted in another window). Keeping its id would send the next turn
          // into a conversation nobody can open; start clean and say why.
          setConversations((previous) => previous.filter((row) => row.id !== id))
          newChat()
          setError(failure.message)
          return
        }
        if (activeRef.current === id && previous.id) {
          // A transient failure is not a reason to lose the chat that was open. A 404 was handled
          // above by a clean new chat, which is the only truthful destination.
          activeRef.current = previous.id
          setActiveId(previous.id)
          savePrefs({ conversation: previous.id })
          setItems(previous.items)
          switchDraftContext(id, previous.id)
          earliestSeq.current = previous.earlier
          setHasEarlier(previous.more)
          setLoading(false)
        }
        setError(failure instanceof ApiError ? failure.message : (failure as Error).message)
      } finally {
        // Only the conversation the reader is looking at may leave the switching skeleton: a stale
        // answer must not clear the one the new request just put up.
        if (activeRef.current === id || !activeRef.current) setLoading(false)
      }
    },
    [hasEarlier, newChat, patchAssistant, startStream, stopStream, switchDraftContext],
  )

  /** A new conversation that starts in the same folder as an existing one.
   *
   * The sidebar's folder header asks for this: the browser holds a label, not a path, so it names
   * the folder by a conversation already in it and the server copies the binding.
   */
  const newConversationIn = useCallback(
    async (sourceId: string) => {
      if (!sourceId) return false
      try {
        const payload = await post<{ conversation?: Conversation }>('/conversations', {
          provider: config.provider,
          model: config.model,
          skills: config.skills,
          mode: config.mode,
          workspace_from: sourceId,
        })
        const created = payload.conversation
        if (!created?.id) return false
        // Bumped before the insert: a list read already in flight must not drop the new row and
        // leave the page on a conversation its sidebar does not show.
        refreshSeq.current += 1
        setConversations((previous) => [created, ...previous.filter((row) => row.id !== created.id)])
        await openConversation(created.id)
        return true
      } catch (failure) {
        setError(failure instanceof ApiError ? failure.message : (failure as Error).message)
        return false
      }
    },
    [config.mode, config.model, config.provider, config.skills, openConversation],
  )

  /** Move a conversation into the folder another conversation sits in (a drag onto a group).
   *
   * Same contract as the dialog path: the server resolves the folder and answers the updated row,
   * so the sidebar moves the chat even when the list refresh that follows fails.
   */
  const moveConversationTo = useCallback(
    async (conversationId: string, sourceId: string) => {
      if (!conversationId || !sourceId || conversationId === sourceId) return false
      try {
        const payload = await post<{ conversation?: Conversation }>(
          `/conversations/${encodeURIComponent(conversationId)}/workspace`,
          { from_conversation: sourceId },
        )
        if (payload.conversation) mergeConversation(payload.conversation)
        return true
      } catch (failure) {
        setError(failure instanceof ApiError ? failure.message : (failure as Error).message)
        return false
      }
    },
    [mergeConversation],
  )

  /** Prepend the page before the oldest row the reader holds; the cursor is that row's seq. */
  const loadEarlier = useCallback(async () => {
    const id = activeRef.current
    const before = earliestSeq.current
    if (!id || !before || loadingEarlierRef.current) return
    loadingEarlierRef.current = true
    setLoadingEarlier(true)
    try {
      const payload = await json<ConversationPayload>(
        `/conversations/${encodeURIComponent(id)}?limit=${MESSAGE_PAGE}&before=${before}`,
      )
      if (activeRef.current !== id) return
      const older = fromStored(payload.messages || [])
      if (older.length) setItems((previous) => [...older, ...previous])
      setHasEarlier(Boolean(payload.has_earlier))
      earliestSeq.current = Number(payload.messages?.[0]?.seq || 0)
    } catch (failure) {
      setError(failure instanceof ApiError ? failure.message : (failure as Error).message)
    } finally {
      loadingEarlierRef.current = false
      setLoadingEarlier(false)
    }
  }, [])

  const branch = useCallback(
    async (messageId: string) => {
      if (!activeRef.current) return false
      try {
        const payload = await post<{ conversation?: Conversation }>(
          `/conversations/${encodeURIComponent(activeRef.current)}/branch`,
          { message_id: messageId },
        )
        const id = String(payload.conversation?.id || '')
        if (!id) return false
        await openConversation(id)
        return true
      } catch (failure) {
        setError(failure instanceof ApiError ? failure.message : (failure as Error).message)
        return false
      }
    },
    [openConversation],
  )

  const addReference = useCallback((row: Reference) => {
    if (!row.kind || !row.id) return
    setReferences((previous) =>
      previous.some((item) => item.kind === row.kind && item.id === row.id) ? previous : [...previous, row],
    )
  }, [])

  const removeReference = useCallback((kind: string, id: string) => {
    setReferences((previous) => previous.filter((row) => !(row.kind === kind && row.id === id)))
  }, [])

  const clearError = useCallback(() => setError(''), [])
  const fail = useCallback((message: string) => setError(String(message || '')), [])

  /* A "trace" conversation is written by the run's LLM writer, not by a turn this page started:
     its rows are appended while we watch. Poll the conversation until the closing `trace_result`
     row lands (the classic panel's pumpTraceStream rule), and stop if the reader moves away. */
  const followConversation = useCallback(
    async (id: string) => {
      if (!id) return
      stopStream()
      setError('')
      switchDraftContext(activeRef.current, id)
      setQueueHold(false)
      setPending([])
      setOtherPending((previous) => previous.filter((row) => row.conversation_id !== id))
      setActiveId(id)
      activeRef.current = id
      savePrefs({ conversation: id })
      followRef.current = id
      setLoading(true)
      const deadline = Date.now() + 180000
      try {
        while (Date.now() < deadline && activeRef.current === id && followRef.current === id) {
          const payload = await json<ConversationPayload>(`/conversations/${encodeURIComponent(id)}`)
          // The reader may have switched (or sent a message, which cancels the follow) while this
          // fetch was in flight; painting now would overwrite the transcript they are looking at.
          if (activeRef.current !== id || followRef.current !== id) return
          const messages = payload.messages || []
          setItems(fromStored(messages))
          if (payload.conversation) {
            const conversation = payload.conversation
            setConversations((previous) => [conversation, ...previous.filter((row) => row.id !== id)])
          }
          if (messages.some((row) => String((row.meta || {}).kind || '') === 'trace_result')) break
          await new Promise<void>((resolve) => window.setTimeout(resolve, 1200))
        }
      } catch (failure) {
        setError((failure as Error).message)
      } finally {
        if (followRef.current === id) followRef.current = ''
        // A reader who moved to a new chat must not inherit this trace loop's "loading" state.
        if (activeRef.current === id || !activeRef.current) setLoading(false)
      }
    },
    [stopStream, switchDraftContext],
  )

  /* An artifact group is pinned to the conversation, not the page: the server records which one the
     assistant works on, so the next turn re-reads those artifacts. */
  const mountGroup = useCallback(
    async (groupId: string) => {
      if (!groupId) return
      const conversation = await ensureConversation()
      const payload = await post<{ conversation?: Conversation }>(
        `/conversations/${encodeURIComponent(conversation)}/workspace`,
        { group_id: groupId },
      )
      // The binding answered its own row: a mounted group is a new folder, so the sidebar moves
      // the chat now instead of waiting for a list refresh that may not happen.
      if (payload.conversation) mergeConversation(payload.conversation)
    },
    [ensureConversation, mergeConversation],
  )


  useEffect(() => {
    if (loadedRef.current) return
    loadedRef.current = true
    const prefs = loadPrefs()
    void (async () => {
      setLoading(true)
      try {
        const payload = await json<Bootstrap>(`/bootstrap?provider=${encodeURIComponent(prefs.provider)}`)
        const providers = payload.providers || []
        const known = providers.some((row) => row.id === prefs.provider)
        const provider = known ? prefs.provider : providers[0]?.id || prefs.provider
        const providerRow = providers.find((row) => row.id === provider)
        payload.providers = providers
        const model = modelFor(providerRow?.models, prefs.models[provider] || '')
        if (providerRow && model && !(providerRow.models || []).some((row) => row.id === model)) {
          providerRow.models = [{ id: model, label: model }, ...(providerRow.models || [])]
        }
        setBootstrap(payload)
        // One browser, several accounts: a conversation id from the account that just signed out
        // is a guaranteed 404 in the one that signed in. Keys stay (they are browser choices), the
        // conversation does not.
        const account = String(payload.account || '')
        const storedAccount = String(prefs.account || '')
        if (account && storedAccount && account !== storedAccount) {
          prefs.conversation = ''
          savePrefs({ conversation: '' })
        }
        if (account) savePrefs({ account })
        setConversations(payload.conversations || [])
        // `/bootstrap` paints twenty rows for the first frame; the list and its local search want
        // the same page size the sidebar refresh uses (500 is the server's cap).
        void refreshConversations()
        if (!configTouched.current) setConfig((previous) => ({ ...previous, provider, model }))
        // A provider's own list (a local daemon, or a gateway that publishes one) arrives AFTER
        // the first paint: awaiting it here made the panel wait seconds before drawing.
        for (const row of providers) {
          if (row.local_only || row.public_models) void loadModels(row.id)
        }
        if (prefs.conversation && !activeRef.current) await openConversation(prefs.conversation)
      } catch (failure) {
        setError(failure instanceof ApiError ? failure.message : (failure as Error).message)
      } finally {
        setLoading(false)
      }
    })()
    return () => stopStream()
  }, [openConversation, refreshConversations, stopStream])

  const send = useCallback(
    async (
      text: string,
      files: { id: string; name: string }[] = [],
      after?: () => void,
      carried?: { references: Reference[]; quote: string; fromComposer?: boolean; config?: ComposerConfig },
    ) => {
      const trimmed = text.trim()
      if (!trimmed && !files.length) return false
      // A new chat's context lives under the blank-chat key even after `ensureConversation` mints
      // the row, so remember which draft this message is consuming before anything moves.
      const draftKey = activeRef.current || NEW_CHAT_ID
      // Only the composer lends its pending @ references / quote to the message. A programmatic
      // turn (a monitor delivery, a palette summary, an artifact implementation) passes an empty
      // context instead of silently stealing what the reader is composing.
      const attached = carried ? carried.references : references
      const selection = carried ? carried.quote : quote
      const fromComposer = carried ? Boolean(carried.fromComposer) : true
      // A queued turn keeps the brain it was composed with; the live picker belongs to the next one.
      const chosen = carried?.config || config
      if (pending.length) {
        setError(t('ai.answerPendingFirst'))
        return false
      }
      if (runningRef.current || sendingRef.current) {
        setQueued((previous) => [
          ...previous,
          {
            id: `q-${Date.now()}-${previous.length}`,
            conversation: activeRef.current,
            text: trimmed,
            files,
            references: attached.map((row) => ({ ...row })),
            quote: selection,
            config: { ...chosen },
            after,
          },
        ])
        if (fromComposer) forgetDraftContext(draftKey)
        setError('')
        return true
      }
      const prefs = loadPrefs()
      const provider = bootstrap?.providers?.find((row) => row.id === chosen.provider)
      const runtime = String(chosen.runtime || '')
      if (!runtime) {
        if (chosen.localOnly && provider && !provider.local_only) {
          setError(t('ai.localOnlyBlocked'))
          return false
        }
        if (provider?.requires_key && !prefs.keys[chosen.provider]) {
          setError(t('ai.keyMissing'))
          return false
        }
        if (!chosen.model) {
          setError(t('ai.modelMissing'))
          return false
        }
      }
      queueHoldFor.current = ''
      setQueueHold(false)
      const stamp = Date.now()
      const userItem: Item = { kind: 'user', id: `u-${stamp}`, text: trimmed, files: files.map((file) => file.name) }
      const reply = assistantItem(`a-${stamp}`)
      setItems((previous) => [...previous, userItem, reply])
      setError('')
      let conversation = activeRef.current
      sendingRef.current = true
      try {
        conversation = await ensureConversation(chosen)
      } catch (failure) {
        sendingRef.current = false
        patchAssistant(reply.id, (item) => {
          item.status = 'error'
          item.error = (failure as Error).message
        })
        setError((failure as Error).message)
        return false
      }
      sendingRef.current = false
      const body = {
        text: trimmed,
        conversation_id: conversation,
        provider: runtime ? '' : chosen.provider,
        model: chosen.model,
        runtime,
        scope: runtime ? chosen.scope : '',
        api_key: prefs.keys[chosen.provider] || '',
        thinking: !runtime && chosen.thinking && thinkingCapable(provider, chosen.model),
        web_search: !runtime && chosen.search && (provider?.capabilities || []).includes('web_search'),
        agent_mode: chosen.mode,
        skills: runtime ? [] : chosen.skills,
        context: selection ? { selection } : {},
        references: attached.map((row) => ({ kind: row.kind, id: row.id })),
        attachments: files.map((file) => file.id),
      }
      if (fromComposer) forgetDraftContext(draftKey)
      const outcome = await startStream('/chat', body, reply.id)
      if (outcome === 'ok') after?.()
      return true
    },
    [
      bootstrap,
      config,
      ensureConversation,
      forgetDraftContext,
      patchAssistant,
      pending,
      quote,
      references,
      startStream,
    ],
  )

  /** The key and provider the server will actually resume or retry with.
   *
   * The composer's picker names the NEXT turn's brain; `/answer` and `/retry` read the conversation
   * or the last turn instead. Sending the picker's key after a mid-turn switch handed provider A
   * the key of provider B, which the server accepted (it only checks non-empty) and A rejected 401.
   */
  const storedProviderKey = useCallback(
    (conversationId: string) => {
      const row = conversations.find((item) => item.id === conversationId)
      if (row?.runtime) return { provider: '', key: '', requires: false }
      const providerId = String(row?.provider || config.provider || '')
      const provider = bootstrap?.providers?.find((item) => item.id === providerId)
      return {
        provider: providerId,
        key: loadPrefs().keys[providerId] || '',
        requires: Boolean(provider?.requires_key),
      }
    },
    [bootstrap, config.provider, conversations],
  )

  const answer = useCallback(
    async (payload: {
      callId: string
      approved?: boolean
      answers?: Record<string, { optionIds?: readonly string[]; text?: string }>
      text?: string
    }) => {
      const conversation = activeRef.current
      if (!conversation) return
      const stored = storedProviderKey(conversation)
      if (stored.requires && !stored.key) {
        setError(t('ai.keyMissing'))
        return
      }
      // The card is drawn from a tool block; without one there is nothing to patch and every event
      // of the resumed turn would land on the empty id below. Speak instead of answering into a void.
      const owner = findOwner(payload.callId)
      if (!owner) {
        setError(t('ai.answerStale'))
        return
      }
      // Remembered before the tray drops it: a failed request must put the card back, or the turn
      // stays `awaiting_user` on the server with nothing left to click.
      const decision = pendingRef.current.find((row) => row.callId === payload.callId)
      let answers: Record<string, unknown> = {}
      if (payload.answers) {
        const rows = Object.entries(payload.answers).map(([id, value]) => ({
          id,
          selected: [...(value.optionIds || [])],
          ...(value.text ? { custom: value.text } : {}),
        }))
        answers = { [payload.callId]: rows }
      } else {
        answers = { approved: Boolean(payload.approved) }
      }
      patchAssistant(owner, (item) => {
        const block = item.blocks.find(
          (entry) =>
            entry.type === 'tool' && (entry.id === payload.callId || entry.pendingId === payload.callId),
        )
        if (block?.type === 'tool') {
          block.pending = false
          block.status = 'done'
          block.result = answers
        }
        item.status = 'running'
      })
      setRunning(true)
      setPending((previous) => previous.filter((row) => row.callId !== payload.callId))
      const outcome = await startStream(
        '/answer',
        {
          conversation_id: conversation,
          call_id: payload.callId,
          answers,
          // The card's answer resumes the turn, which calls the provider again; the key stays in the
          // browser per request, so a body without it made the provider answer 401 under the stream.
          api_key: stored.key,
        },
        owner,
      )
      if (outcome === 'failed') {
        if (decision) {
          setPending((previous) =>
            previous.some((row) => row.callId === decision.callId) ? previous : [...previous, decision],
          )
        }
        patchAssistant(owner, (item) => {
          const block = item.blocks.find(
            (entry) =>
              entry.type === 'tool' && (entry.id === payload.callId || entry.pendingId === payload.callId),
          )
          if (block?.type === 'tool') {
            block.pending = true
            block.status = 'running'
            block.result = undefined
          }
          item.status = 'paused'
        })
      }
    },
    [bootstrap, patchAssistant, startStream, storedProviderKey],
  )

  function findOwner(callId: string): string {
    const owner = itemsRef.current.find(
      (item): item is Extract<Item, { kind: 'assistant' }> =>
        item.kind === 'assistant' &&
        item.blocks.some(
          (block) => block.type === 'tool' && (block.id === callId || block.pendingId === callId),
        ),
    )
    return owner?.id || ''
  }

  /** Add a note the running turn will read at its next model call. */
  const steer = useCallback(
    async (text: string) => {
      const trimmed = text.trim()
      if (!trimmed || !activeRef.current) return false
      try {
        await post('/steer', {
          conversation_id: activeRef.current,
          text: trimmed,
        })
        const running = itemsRef.current.find(
          (item): item is Extract<Item, { kind: 'assistant' }> =>
            item.kind === 'assistant' && item.status === 'running',
        )
        if (running) {
          patchAssistant(running.id, (item) => {
            item.blocks.push({ type: 'note', text: t('ai.steerQueued') })
          })
        }
        return true
      } catch (failure) {
        setError(failure instanceof ApiError ? failure.message : (failure as Error).message)
        return false
      }
    },
    [patchAssistant],
  )

  const queueMessage = useCallback((text: string, files: { id: string; name: string }[] = []) => {
    const trimmed = text.trim()
    if (!trimmed && !files.length) return false
    setQueued((previous) => [
      ...previous,
      {
        id: `q-${Date.now()}-${previous.length}`,
        conversation: activeRef.current,
        text: trimmed,
        files,
        references: references.map((row) => ({ ...row })),
        quote,
        config: { ...config },
      },
    ])
    forgetDraftContext(activeRef.current)
    setError('')
    return true
  }, [config, forgetDraftContext, quote, references])

  const removeQueued = useCallback((id: string) => {
    setQueued((previous) => previous.filter((row) => row.id !== id))
  }, [])

  const resumeQueue = useCallback(() => {
    queueHoldFor.current = ''
    setQueueHold(false)
  }, [])

  const steerQueued = useCallback(
    async (id: string) => {
      const row = queued.find((item) => item.id === id)
      if (!row || row.files.length) return false
      const sent = await steer(row.text)
      if (sent) removeQueued(id)
      return sent
    },
    [queued, removeQueued, steer],
  )

  const stop = useCallback(async (hold = true) => {
    if (followRef.current) {
      followRef.current = ''
      setLoading(false)
    }
    if (hold) {
      queueHoldFor.current = activeRef.current
      setQueueHold(true)
    }
    setStopping(true)
    try {
      const answer = await post<{ stopped?: boolean }>('/stop', { conversation_id: activeRef.current })
      // `stopped: false` means no live runner owns this conversation in this process (the turn may
      // be driven by another window, or already finished). Nothing is stopping, so do not leave the
      // composer saying 正在停止: the open stream settles on its own.
      if (answer.stopped === false) setStopping(false)
    } catch {
      setStopping(false)
    }
  }, [])

  // A message typed mid-turn waits for that turn to end, then goes out as the next turn. It is kept
  // per conversation: switching chats must not send it into the wrong one. A stop holds the queue
  // so the user's cancel means "stop", not "start the next one".
  const dispatching = useRef('')
  useEffect(() => {
    if (running || loading || queueHold || pending.length) return
    const next = queued.find((row) => row.conversation === activeId)
    if (!next || dispatching.current) return
    dispatching.current = next.id
    void send(next.text, next.files, next.after, {
      references: next.references,
      quote: next.quote,
      fromComposer: false,
      config: next.config,
    }).then((sent) => {
      dispatching.current = ''
      if (sent) setQueued((previous) => previous.filter((row) => row.id !== next.id))
      else {
        queueHoldFor.current = activeRef.current
        setQueueHold(true)
      }
    })
  }, [activeId, loading, pending.length, queueHold, queued, running, send])

  const retry = useCallback(async () => {
    if (!activeRef.current) return
    const stored = storedProviderKey(activeRef.current)
    const provider = bootstrap?.providers?.find((row) => row.id === stored.provider)
    // The preference, not a stale render's copy: retry is rebuilt only when the provider changes.
    if (loadPrefs().localOnly && provider && !provider.local_only) {
      setError(t('ai.localOnlyBlocked'))
      return
    }
    if (stored.requires && !stored.key) {
      setError(t('ai.keyMissing'))
      return
    }
    const reply = assistantItem(`a-${Date.now()}`)
    setItems((previous) => [...previous, reply])
    await startStream(
      '/retry',
      { conversation_id: activeRef.current, api_key: stored.key },
      reply.id,
    )
  }, [bootstrap, startStream, storedProviderKey])

  const updateConfig = useCallback((patch: Partial<ComposerConfig>) => {
    configTouched.current = true
    setConfig((previous) => {
      const next = { ...previous, ...patch }
      // Choosing a built-in provider is a switch away from an external agent. Every provider door
      // (the composer, Settings, the page's setProvider command) goes through this one place; the
      // runtime picker is the only caller that names `runtime` explicitly.
      if (patch.provider !== undefined && patch.runtime === undefined) next.runtime = ''
      const prefs = loadPrefs()
      savePrefs({
        provider: next.provider,
        models: { ...prefs.models, [next.provider]: next.model },
        skills: next.skills,
        thinking: next.thinking,
        search: next.search,
        localOnly: next.localOnly,
        runtime: next.runtime,
        runtimeScope: next.scope,
      })
      return next
    })
  }, [])

  /** Plan mode is a conversation setting: it survives a reload and applies to answer/retry too. */
  const setMode = useCallback(
    async (mode: 'build' | 'plan') => {
      const previousMode = configRef.current.mode
      setConfig((previous) => ({ ...previous, mode }))
      if (!activeRef.current) return true
      try {
        await json(`/conversations/${encodeURIComponent(activeRef.current)}`, {
          method: 'PATCH',
          body: JSON.stringify({ mode }),
        })
        return true
      } catch (failure) {
        // The switch is a conversation fact, not a local preference: a failed write must not
        // leave the panel claiming a mode the server never accepted.
        setConfig((previous) => ({ ...previous, mode: previousMode }))
        setError(failure instanceof ApiError ? failure.message : (failure as Error).message)
        return false
      }
    },
    [],
  )

  const saveProviderKey = useCallback((provider: string, key: string) => {
    setKey(provider, key)
    setKeysVersion((value) => value + 1)
  }, [])

  /** The studio edits skills outside the composer; the picker's list is the same server answer. */
  const refreshSkills = useCallback(async () => {
    try {
      const payload = await json<{ skills?: Skill[] }>('/skills')
      setBootstrap((previous) => (previous ? { ...previous, skills: payload.skills || [] } : previous))
    } catch {
      // the composer keeps its last list; the studio names its own failure
    }
  }, [])

  /** The working folder is the server's answer; the header chip paints what it just accepted. */
  const setWorkspace = useCallback((workspace: WorkspaceState) => {
    setBootstrap((previous) => (previous ? { ...previous, workspace } : previous))
  }, [])

  /** Persist one server-side setting and keep the bootstrap snapshot truthful (Settings re-reads it). */
  const saveSetting = useCallback(async (key: string, value: unknown) => {
    await post('/settings', { key, value })
    setBootstrap((previous) =>
      previous ? { ...previous, settings: { ...(previous.settings || {}), [key]: value } } : previous,
    )
  }, [])

  return {
    bootstrap,
    /** The server's own verdict: a cloud host has no user machine, so the folder doors are gone. */
    cloud: Boolean(bootstrap?.runtime?.cloud),
    conversations,
    activeId,
    items,
    running,
    stopping,
    loading,
    hasEarlier,
    loadingEarlier,
    loadEarlier,
    error,
    config,
    keysVersion,
    references,
    quote,
    setQuote,
    pending,
    otherPending,
    queued,
    queueHold,
    send,
    answer,
    stop,
    branch,
    steer,
    queueMessage,
    removeQueued,
    steerQueued,
    resumeQueue,
    retry,
    newChat,
    openConversation,
    updateConfig,
    setMode,
    saveProviderKey,
    refreshConversations,
    mergeConversation,
    newConversationIn,
    moveConversationTo,
    refreshSkills,
    setWorkspace,
    saveSetting,
    loadModels,
    runtimeModels,
    loadRuntimeModels,
    addReference,
    removeReference,
    clearError,
    fail,
    ensureConversation,
    followConversation,
    mountGroup,
  }
}

export type Session = ReturnType<typeof useAiSession>
