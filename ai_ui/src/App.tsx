import { useEffect, useMemo, useState } from 'react'
import {
  AssistantRuntimeProvider,
  AuiConfig,
  Tools,
  defineToolkit,
  useExternalStoreRuntime,
  type AppendMessage,
  type ThreadMessageLike,
  type ToolCallMessagePartComponent,
} from '@assistant-ui/react'

import { t } from './i18n'
import { del, json } from './api'
import { toThreadMessage, type Conversation } from './model'
import { useAiSession } from './useAiSession'
import { attachmentAdapter } from './attachments'
import { SessionContext } from './session-context'
import { CommandBridge } from './CommandBridge'
import { CommandPalette } from './CommandPalette'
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
    hasEarlier: session.hasEarlier,
    onLoadEarlier: session.loadEarlier,
    onNew: async (message: AppendMessage) => {
      const files = (message.attachments ?? []).map((attachment) => ({
        id: attachment.id,
        name: attachment.name,
      }))
      await session.send(textOf(message), files)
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
    const root = document.querySelector<HTMLElement>('.cixi-ai-root')
    if (!root) return
    const over = (event: DragEvent) => {
      if (event.dataTransfer?.types.includes('application/x-cixi-ref')) {
        event.preventDefault()
        event.dataTransfer.dropEffect = 'copy'
      }
    }
    const drop = (event: DragEvent) => {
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
    root.addEventListener('dragover', over)
    root.addEventListener('drop', drop)
    return () => {
      root.removeEventListener('dragover', over)
      root.removeEventListener('drop', drop)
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
