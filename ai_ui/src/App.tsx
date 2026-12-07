import { useEffect, useMemo, useState } from 'react'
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
import { confirmAction } from './host'
import { toThreadMessage, type Conversation } from './model'
import { useAiSession } from './useAiSession'
import { attachmentAdapter } from './attachments'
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

function textOf(message: AppendMessage): string {
  return (message.content ?? [])
    .map((part) => (part.type === 'text' ? part.text : ''))
    .join('')
}

export default function App() {
  const session = useAiSession()
  const [paletteOpen, setPaletteOpen] = useState(false)
  const openPanel = usePanelStore((state) => state.open)
  const toggleSide = usePanelStore((state) => state.toggleSide)
  /* A loaded panel contributes tool cards; the version counter is what re-renders the toolkit. */
  const contributions = useContributions()
  const config = useMemo(() => AuiConfig({ tools: Tools({ toolkit: buildToolkit() }) }), [contributions])

  const messages = useMemo(() => session.items.map(toThreadMessage), [session.items])

  const threadList = useMemo(
    () => ({
      threadId: session.activeId || undefined,
      isLoading: session.loading,
      threads: session.conversations.map((row: Conversation) => ({
        status: 'regular' as const,
        id: row.id,
        remoteId: row.id,
        title: row.title || t('ai.noConversation'),
        // The thread list buckets by last activity (Today/Yesterday/Earlier); without the date
        // every row fell into one flat list and the grouping code was unreachable.
        lastMessageAt: row.updated_at ? new Date(row.updated_at) : undefined,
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
        if (id === session.activeId) session.newChat()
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
        setPaletteOpen((open) => !open)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])

  return (
    <SessionContext.Provider value={session}>
      <AssistantRuntimeProvider runtime={runtime} config={config}>
        <CommandBridge />
        <ConfirmHost />
        <CommandPalette
          open={paletteOpen}
          onClose={() => setPaletteOpen(false)}
          onNew={() => {
            openPanel('chat')
            session.newChat()
          }}
          onSessions={() => toggleSide('sessions')}
          onSettings={() => openPanel('settings')}
          onMonitors={() => openPanel('monitors')}
          onStudio={() => openPanel('skills')}
        />
        <PanelShell session={session} />
      </AssistantRuntimeProvider>
    </SessionContext.Provider>
  )
}
