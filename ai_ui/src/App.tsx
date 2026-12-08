import { Component, useEffect, useMemo, useRef, useState, type ErrorInfo, type ReactNode } from 'react'
import {
  AssistantRuntimeProvider,
  AuiConfig,
  MessageNotSentError,
  Tools,
  defineToolkit,
  useExternalStoreRuntime,
  type AppendMessage,
  type ThreadMessageLike,
  type ToolCallMessagePartComponent,
} from '@assistant-ui/react'

import { t } from './i18n'
import { del, json } from './api'
import { takePaletteRequest } from './commands'
import { useShell } from './DockFrame'
import { confirmAction } from './host'
import { toThreadMessage, type Conversation, type Item } from './model'
import { NEW_CHAT_ID, useAiSession } from './useAiSession'
import { attachmentAdapter } from './attachments'
import { clearComposerDraft, ComposerDrafts } from './ComposerDrafts'
import { SessionContext } from './session-context'
import { CommandBridge } from './CommandBridge'
import { CommandPalette } from './CommandPalette'
import { ConfirmHost } from './ConfirmHost'
import { PanelShell } from './shell/PanelShell'
import { usePanelStore } from './shell/store'
import { useContributions } from './shell/useContributions'
import { mergeToolUIs, type ToolkitRow } from './shell/contributions'
import {
  ApprovalToolUI,
  ArtifactToolUI,
  BrowserToolUI,
  PlanToolUI,
  QuestionToolUI,
  SubagentToolUI,
} from './ToolUIs'

const BUILTIN_TOOL_UIS: Record<string, ToolCallMessagePartComponent> = {
  ask_user_question: QuestionToolUI,
  request_approval: ApprovalToolUI,
  present_artifact: ArtifactToolUI,
  update_plan: PlanToolUI,
  task: SubagentToolUI,
  browser_open: BrowserToolUI,
  browser_screenshot: BrowserToolUI,
}

/** One toolkit from the built-in cards plus whatever a loaded panel contributed.
 *
 * Built-ins win a name clash: the tables are for NEW cards, and a panel that re-registers
 * `present_artifact` must not be able to replace the product's card (see `mergeToolUIs`). */
function buildToolkit() {
  const rows: Record<string, ToolkitRow> = {}
  for (const [name, render] of Object.entries(BUILTIN_TOOL_UIS)) {
    rows[name] = { type: 'backend', display: 'standalone', render }
  }
  return defineToolkit(mergeToolUIs(rows) as Parameters<typeof defineToolkit>[0])
}

/** The whole island, not one panel: a throw in the chat used to blank the dock with no way back. */
class IslandBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    // One attributed line; the reader gets a reload door instead of an empty surface.
    console.error('AI island failed:', error, info.componentStack)
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 p-6 text-center">
        <p className="text-[13px] font-medium">{t('ai.ui.crashed')}</p>
        <button
          type="button"
          className="border-border text-muted-foreground hover:text-foreground rounded-sm border px-2 py-1 text-[11px]"
          onClick={() => location.reload()}
        >
          {t('ai.ui.reload')}
        </button>
      </div>
    )
  }
}

function textOf(message: AppendMessage): string {
  return (message.content ?? [])
    .map((part) => (part.type === 'text' ? part.text : ''))
    .join('')
}

export default function App() {
  const session = useAiSession()
  const shell = useShell()
  const [paletteOpen, setPaletteOpen] = useState(false)
  // The product's language switch writes data-lang on <body> and repaints its own DOM. React sees
  // no state change, so the island kept its old words until an unrelated poll re-rendered it.
  const [langTick, bumpLanguage] = useState(0)
  const openPanel = usePanelStore((state) => state.open)
  const toggleSide = usePanelStore((state) => state.toggleSide)
  /* A loaded panel contributes tool cards; the version counter is what re-renders the toolkit. */
  const contributions = useContributions()
  const config = useMemo(() => AuiConfig({ tools: Tools({ toolkit: buildToolkit() }) }), [contributions])

  /* A streamed token replaces only the assistant item it belongs to. Converting every message into
     a new object on every token made a long transcript re-render as one unit; the cache keeps the
     untouched messages identical. */
  const messageCache = useRef(new Map<string, { item: Item; message: ThreadMessageLike }>())
  const messages = useMemo(() => {
    const cache = messageCache.current
    const next: ThreadMessageLike[] = []
    const seen = new Set<string>()
    for (const item of session.items) {
      seen.add(item.id)
      const hit = cache.get(item.id)
      if (hit && hit.item === item) {
        next.push(hit.message)
        continue
      }
      const message = toThreadMessage(item)
      cache.set(item.id, { item, message })
      next.push(message)
    }
    for (const id of [...cache.keys()]) if (!seen.has(id)) cache.delete(id)
    return next
  }, [session.items, langTick])

  const threadList = useMemo(
    () => ({
      // A real id for the blank chat too: the composer draft is keyed the same way, and the
      // library only swaps the thread runtime when this value changes.
      threadId: session.activeId || NEW_CHAT_ID,
      isLoading: session.loading,
      threads: session.conversations.map((row: Conversation) => ({
        status: 'regular' as const,
        id: row.id,
        remoteId: row.id,
        title: row.title || t('ai.noConversation'),
        // Groups are working folders; a row's last activity still orders the groups and the rows
        // inside one, so the date is carried even though the day buckets are gone.
        lastMessageAt: row.updated_at ? new Date(row.updated_at) : undefined,
        // The sidebar groups by working folder; the label is the public identity and the kind
        // separates a chosen folder from the conversation's own sandbox directory.
        custom: {
          workspaceKind: row.workspace_kind || '',
          workspaceLabel: row.workspace_label || '',
        },
      })),
      onSwitchToThread: (id: string) => {
        openPanel('chat')
        void session.openConversation(id)
      },
      onSwitchToNewThread: () => {
        openPanel('chat')
        session.newChat()
      },
      onRename: async (id: string, title: string) => {
        // The one HTTP door, and a refusal the reader can see: a bare fetch checked neither, so a
        // rejected rename rolled back silently on the next list refresh.
        try {
          await json(`/conversations/${encodeURIComponent(id)}`, {
            method: 'PATCH',
            body: JSON.stringify({ title }),
          })
        } catch (failure) {
          session.fail((failure as Error).message)
          return
        }
        await session.refreshConversations()
      },
      onDelete: async (id: string) => {
        // Deleting is irreversible; the page's one dialog shell answers, not a guessed confirm.
        if (!(await confirmAction(t('ai.confirmDeleteConversation')))) return
        try {
          await del(`/conversations/${encodeURIComponent(id)}`)
        } catch (failure) {
          session.fail((failure as Error).message)
          return
        }
        if (id === session.activeId) session.newChat()
        await session.refreshConversations()
      },
      onArchive: async (id: string) => {
        try {
          await json(`/conversations/${encodeURIComponent(id)}`, {
            method: 'PATCH',
            body: JSON.stringify({ archived: true }),
          })
        } catch (failure) {
          session.fail((failure as Error).message)
          return
        }
        if (id === session.activeId) {
          // Archiving hides the turn; a live runner would keep spending with no transcript in view.
          await session.stop()
          session.newChat()
        }
        await session.refreshConversations()
      },
    }),
    // The runtime reloads its list when the adapter identity changes, so this object may only change
    // when the list itself does — not on every streaming token.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [session.conversations, session.activeId, session.loading],
  )

  const runtime = useExternalStoreRuntime<ThreadMessageLike>({
    messages,
    convertMessage: (message) => message,
    isRunning: session.running,
    isLoading: session.loading,
    // A conversation that is still loading has not painted its transcript; a send would be
    // appended to the old items and then erased by the arriving snapshot. The composer waits.
    isSendDisabled: session.loading,
    hasEarlier: session.hasEarlier,
    onLoadEarlier: session.loadEarlier,
    onNew: async (message: AppendMessage) => {
      const files = (message.attachments ?? []).map((attachment) => ({
        id: attachment.id,
        name: attachment.name,
      }))
      // The library cleared the composer at dispatch; this draft was just sent, so a later visit
      // must not hand the same text back. A refusal re-fills the composer and the bridge saves it.
      clearComposerDraft(session.activeId)
      const sent = await session.send(textOf(message), files)
      // The library cleared the draft at dispatch; a pre-flight refusal must hand it back so a
      // missing key or a waiting question card cannot eat what the reader just typed.
      if (!sent) throw new MessageNotSentError()
    },
    onCancel: async () => {
      await session.stop()
    },
    onReload: async () => {
      await session.retry()
    },
    onRespondToToolApproval: async (options) => {
      await session.answer({
        callId: options.approvalId,
        approved: options.approved,
        answers: options.answers,
        text: options.text,
      })
    },
    adapters: { threadList, attachments: attachmentAdapter },
  })

  useEffect(() => {
    // The tip must be droppable even on the first open: at that moment PanelShell is still on its
    // loading state and `.cixi-ai-root` does not exist yet. Listen on the document and decide per
    // event, so the listener outlives every panel re-render.
    const inside = (target: EventTarget | null) =>
      target instanceof Element && Boolean(target.closest('.cixi-ai-root'))
    const over = (event: DragEvent) => {
      if (!inside(event.target)) return
      if (event.dataTransfer?.types.includes('application/x-cixi-ref')) {
        event.preventDefault()
        event.dataTransfer.dropEffect = 'copy'
      }
    }
    const drop = (event: DragEvent) => {
      if (!inside(event.target)) return
      const raw = event.dataTransfer?.getData('application/x-cixi-ref')
      if (!raw) return
      event.preventDefault()
      try {
        const row = JSON.parse(raw) as { kind?: string; id?: string; label?: string }
        if (row.kind && row.id) {
          session.addReference({ kind: String(row.kind), id: String(row.id), label: row.label })
        }
      } catch {
        // a drag that is not our reference shape is ignored, not an error
      }
    }
    document.addEventListener('dragover', over, true)
    document.addEventListener('drop', drop, true)
    return () => {
      document.removeEventListener('dragover', over, true)
      document.removeEventListener('drop', drop, true)
    }
  }, [session.addReference])

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        if (!shell.visible) {
          // The panel is mounted but display:none; a palette toggled now would be invisible. Reveal
          // the dock and open the palette together.
          shell.show()
          setPaletteOpen(true)
          return
        }
        setPaletteOpen((open) => !open)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [shell.show, shell.visible])

  useEffect(() => {
    // Closing the dock must not leave an invisible palette armed for the next open.
    if (!shell.visible) setPaletteOpen(false)
  }, [shell.visible])

  useEffect(() => {
    // Consume a Ctrl+K that arrived before this panel was mounted (DockFrame held it).
    if (!takePaletteRequest()) return
    if (!shell.visible) shell.show()
    setPaletteOpen(true)
  }, [shell.show, shell.visible])

  useEffect(() => {
    const body = document.body
    if (!body || typeof MutationObserver === 'undefined') return undefined
    let current = body.dataset.lang || ''
    const observer = new MutationObserver(() => {
      const next = body.dataset.lang || ''
      if (next === current) return
      current = next
      // Rebuild the message objects too: their tool cards call t() while rendering.
      messageCache.current.clear()
      bumpLanguage((value) => value + 1)
    })
    observer.observe(body, { attributes: true, attributeFilter: ['data-lang'] })
    return () => observer.disconnect()
  }, [])

  return (
    <SessionContext.Provider value={session}>
      <AssistantRuntimeProvider runtime={runtime} config={config}>
        <ComposerDrafts session={session} />
        <CommandBridge />
        <ConfirmHost />
        <CommandPalette
          open={paletteOpen}
          onClose={() => setPaletteOpen(false)}
          onNew={() => {
            openPanel('chat')
            session.newChat()
          }}
          onChat={() => openPanel('chat')}
          onSessions={() => toggleSide('sessions')}
          onSettings={() => openPanel('settings')}
          onMonitors={() => openPanel('monitors')}
          onStudio={() => openPanel('skills')}
        />
        <IslandBoundary>
          <PanelShell session={session} />
        </IslandBoundary>
      </AssistantRuntimeProvider>
    </SessionContext.Provider>
  )
}
