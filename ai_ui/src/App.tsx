import { useCallback, useMemo, useState } from 'react'
import {
  AssistantRuntimeProvider,
  AuiConfig,
  Tools,
  defineToolkit,
  useExternalStoreRuntime,
  type AppendMessage,
  type ThreadMessageLike,
} from '@assistant-ui/react'
import {
  BellIcon,
  BrainIcon,
  ChevronDownIcon,
  GlobeIcon,
  HistoryIcon,
  KeyRoundIcon,
  LayoutGridIcon,
  Loader2Icon,
  PlusIcon,
  SettingsIcon,
  SparklesIcon,
  XIcon,
} from 'lucide-react'

import { post } from './api'
import { has, t } from './i18n'
import { loadPrefs } from './prefs'
import { toThreadMessage, type Conversation } from './model'
import { useAiSession, type Provider, type Skill } from './useAiSession'
import { attachmentAdapter } from './attachments'
import { ReferenceChips, ReferencePicker } from './References'
import { MonitorsPanel, useMonitors } from './Monitors'
import { RecipeStrip } from './Recipes'
import { SessionContext, StudioContext, type StudioPreset } from './session-context'
import { Studio } from './Studio'
import { Thread } from './components/assistant-ui/elements/thread.aui'
import { ThreadList } from './components/assistant-ui/elements/thread-list.aui'
import { ApprovalToolUI, ArtifactToolUI, PlanToolUI, QuestionToolUI } from './ToolUIs'

const toolkit = defineToolkit({
  ask_user_question: { type: 'backend', display: 'standalone', render: QuestionToolUI },
  request_approval: { type: 'backend', display: 'standalone', render: ApprovalToolUI },
  present_artifact: { type: 'backend', display: 'standalone', render: ArtifactToolUI },
  update_plan: { type: 'backend', display: 'standalone', render: PlanToolUI },
})

const config = AuiConfig({ tools: Tools({ toolkit }) })

function textOf(message: AppendMessage): string {
  return (message.content ?? [])
    .map((part) => (part.type === 'text' ? part.text : ''))
    .join('')
}

function skillName(skill: Skill): string {
  if (skill.name) return skill.name
  const key = skill.name_key || `ai.skill.${skill.id}.name`
  return has(key) ? t(key) : skill.id
}

function providerName(provider: Provider): string {
  const key = provider.label_key || `ai.provider.${provider.id}`
  return has(key) ? t(key) : provider.id
}

export default function App() {
  const session = useAiSession()
  const monitors = useMonitors(session)
  const [sessionsOpen, setSessionsOpen] = useState(false)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [monitorsOpen, setMonitorsOpen] = useState(false)
  const [studioOpen, setStudioOpen] = useState(false)
  const [studioPreset, setStudioPreset] = useState<StudioPreset | null>(null)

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
      onSwitchToThread: (id: string) => session.openConversation(id),
      onSwitchToNewThread: () => session.newChat(),
      onRename: async (id: string, title: string) => {
        await fetch(`/api/ai/ws/conversations/${encodeURIComponent(id)}`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ title }),
        })
        await session.refreshConversations()
      },
      onDelete: async (id: string) => {
        await fetch(`/api/ai/ws/conversations/${encodeURIComponent(id)}`, { method: 'DELETE' })
        if (id === session.activeId) session.newChat()
        await session.refreshConversations()
      },
      onArchive: async (id: string) => {
        await fetch(`/api/ai/ws/conversations/${encodeURIComponent(id)}`, {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ archived: true }),
        })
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

  const active = session.conversations.find((row) => row.id === session.activeId)
  const provider = session.bootstrap?.providers?.find((row) => row.id === session.config.provider)
  const model = provider?.models?.find((row) => row.id === session.config.model)
  const modelLabel = model?.label || model?.id || session.config.model || '—'
  const needsKey = Boolean(provider?.requires_key) && !loadPrefs().keys[session.config.provider]

  const openSettings = useCallback(() => setSettingsOpen(true), [])
  const openStudio = useCallback((preset: StudioPreset) => {
    setStudioPreset(preset)
    setStudioOpen(true)
  }, [])
  const closeStudio = useCallback(() => {
    setStudioOpen(false)
    setStudioPreset(null)
  }, [])

  const Welcome = useMemo(
    () => () => (
      <div className="mx-auto flex max-w-md flex-col items-center gap-3 py-10 text-center">
        <SparklesIcon className="text-muted-foreground size-6" strokeWidth={1.2} />
        <div className="text-base font-medium">{t('ai.welcomeTitle')}</div>
        <p className="text-muted-foreground text-[13px] leading-6">{t('ai.welcomeBody')}</p>
        <div className="flex flex-wrap justify-center gap-2">
          {(session.bootstrap?.skills || []).slice(0, 4).map((skill) => (
            <button
              key={skill.id}
              type="button"
              className="border-border text-muted-foreground hover:text-foreground rounded-sm border px-3 py-1 text-xs"
              onClick={() => session.updateConfig({ skills: [skill.id] })}
            >
              {skillName(skill)}
            </button>
          ))}
        </div>
      </div>
    ),
    // A component identity that changes on every token would remount the panel under the reader.
    [session.bootstrap, session.updateConfig],
  )

  const ComposerBar = useMemo(
    () => () => <ComposerControls session={session} needsKey={needsKey} onOpenSettings={openSettings} />,
    [session.bootstrap, session.config, session.running, session.references, needsKey, openSettings],
  )

  return (
    <SessionContext.Provider value={session}>
      <StudioContext.Provider value={openStudio}>
      <AssistantRuntimeProvider runtime={runtime} config={config}>
        <div className="cixi-ai-root">
        <header className="border-border flex h-11 shrink-0 items-center gap-1.5 border-b px-2">
          <button
            type="button"
            className={
              'hover:bg-foreground/[0.06] rounded-md p-1.5 ' + (sessionsOpen ? 'bg-foreground/[0.06]' : '')
            }
            aria-label={t('ai.sessions')}
            aria-pressed={sessionsOpen}
            onClick={() => setSessionsOpen((open) => !open)}
          >
            <HistoryIcon className="size-4" strokeWidth={1.4} />
          </button>
          <button
            type="button"
            className="hover:bg-foreground/[0.06] relative rounded-md p-1.5"
            aria-label={t('ai.monitor.heading')}
            onClick={() => setMonitorsOpen(true)}
          >
            <BellIcon className="size-4" strokeWidth={1.4} />
            {monitors.events.length ? (
              <span className="bg-(--accent) text-background absolute -end-0.5 -top-0.5 min-w-3 rounded-full px-0.5 text-center text-[9px] leading-3">
                {monitors.events.length}
              </span>
            ) : null}
          </button>
          <div className="min-w-0 flex-1 truncate text-[13px] font-medium">
            {active?.title || t('ai.title')}
          </div>
          <button
            type="button"
            className="text-muted-foreground hover:text-foreground border-border max-w-40 truncate rounded-md border px-2 py-1 text-xs"
            title={`${providerName(provider || ({ id: session.config.provider } as Provider))} / ${modelLabel}`}
            onClick={() => setSettingsOpen(true)}
          >
            {modelLabel}
          </button>
          <button
            type="button"
            className="hover:bg-foreground/[0.06] rounded-md p-1.5"
            aria-label={t('ai.newChat')}
            onClick={() => session.newChat()}
          >
            <PlusIcon className="size-4" strokeWidth={1.4} />
          </button>
          <button
            type="button"
            className="hover:bg-foreground/[0.06] rounded-md p-1.5"
            aria-label={t('ai.studioTitle')}
            onClick={() => setStudioOpen(true)}
          >
            <LayoutGridIcon className="size-4" strokeWidth={1.4} />
          </button>
          <button
            type="button"
            className="hover:bg-foreground/[0.06] rounded-md p-1.5"
            aria-label={t('ai.settings')}
            onClick={() => setSettingsOpen(true)}
          >
            <SettingsIcon className="size-4" strokeWidth={1.4} />
          </button>
        </header>

        {session.error ? (
          <div className="border-destructive/40 bg-destructive/5 text-destructive flex items-start gap-2 border-b px-3 py-2 text-xs">
            <span className="flex-1 whitespace-pre-wrap">{session.error}</span>
            <button type="button" onClick={() => session.clearError()} aria-label="dismiss">
              <XIcon className="size-3.5" />
            </button>
          </div>
        ) : null}

        <div className="cixi-ai-body">
          {sessionsOpen ? (
            <aside className="border-border bg-card flex w-56 shrink-0 flex-col overflow-y-auto border-e p-2">
              <ThreadList />
            </aside>
          ) : null}
          <main className="cixi-ai-thread">
            <Thread
              components={{ Welcome, ComposerBar }}
              autoFocus
            />
          </main>
        </div>

        {settingsOpen ? <SettingsPanel session={session} onClose={() => setSettingsOpen(false)} /> : null}
        {studioOpen ? <Studio session={session} preset={studioPreset} onClose={closeStudio} /> : null}
        {monitorsOpen ? (
          <MonitorsPanel session={session} controller={monitors} onClose={() => setMonitorsOpen(false)} />
        ) : null}
      </div>
      </AssistantRuntimeProvider>
      </StudioContext.Provider>
    </SessionContext.Provider>
  )
}

type Session = ReturnType<typeof useAiSession>

function ComposerControls({
  session,
  needsKey,
  onOpenSettings,
}: {
  session: Session
  needsKey: boolean
  onOpenSettings: () => void
}) {
  const providers = session.bootstrap?.providers || []
  const provider = providers.find((row) => row.id === session.config.provider)
  const models = provider?.models || []
  const skills = session.bootstrap?.skills || []
  const [skillsOpen, setSkillsOpen] = useState(false)

  return (
    <div className="relative flex flex-col gap-1 px-1">
      <RecipeStrip session={session} />
      <ReferencePicker onPick={session.addReference} />
      <ReferenceChips rows={session.references} onRemove={session.removeReference} />
      <div className="flex flex-wrap items-center gap-1.5">
        <select
          className="border-border bg-card text-muted-foreground hover:text-foreground hover:border-foreground/40 max-w-28 rounded-sm border px-2 py-1 text-[11px] outline-none"
          value={session.config.provider}
          onChange={(event) => {
            const next = event.target.value
            const row = providers.find((item) => item.id === next)
            const prefs = loadPrefs()
            session.updateConfig({
              provider: next,
              model: prefs.models[next] || row?.models?.[0]?.id || '',
            })
            if (row?.local_only) void session.loadModels(next)
          }}
        >
          {providers.map((row) => (
            <option key={row.id} value={row.id}>
              {providerName(row)}
            </option>
          ))}
        </select>
        <select
          className="border-border bg-card text-muted-foreground hover:text-foreground hover:border-foreground/40 max-w-48 rounded-sm border px-2 py-1 text-[11px] outline-none"
          value={session.config.model}
          onChange={(event) => session.updateConfig({ model: event.target.value })}
        >
          {!models.some((row) => row.id === session.config.model) && session.config.model ? (
            <option value={session.config.model}>{session.config.model}</option>
          ) : null}
          {models.map((row) => (
          <option key={row.id} value={row.id}>
            {row.label || row.id}
          </option>
        ))}
      </select>

      <div className="relative">
        <button
          type="button"
          className="border-border bg-card text-muted-foreground hover:text-foreground hover:border-foreground/40 inline-flex items-center gap-1 rounded-sm border px-2 py-1 text-[11px]"
          onClick={() => setSkillsOpen((open) => !open)}
        >
          {t('ai.skill')}
          {session.config.skills.length ? ` · ${session.config.skills.length}` : ''}
          <ChevronDownIcon className="size-3" />
        </button>
        {skillsOpen ? (
          <div className="border-border bg-card absolute bottom-7 start-0 z-30 max-h-64 w-56 overflow-y-auto rounded-md border p-1 shadow-(--shadow)">
            <button
              type="button"
              className="hover:bg-foreground/[0.06] w-full rounded px-2 py-1 text-start text-[12px]"
              onClick={() => {
                session.updateConfig({ skills: [] })
                setSkillsOpen(false)
              }}
            >
              {t('ai.skillAuto')}
            </button>
            {skills.map((skill) => (
              <label
                key={skill.id}
                className="hover:bg-foreground/[0.06] flex cursor-pointer items-center gap-2 rounded px-2 py-1 text-[12px]"
              >
                <input
                  type="checkbox"
                  checked={session.config.skills.includes(skill.id)}
                  onChange={(event) => {
                    const next = event.target.checked
                      ? [...session.config.skills, skill.id]
                      : session.config.skills.filter((id) => id !== skill.id)
                    session.updateConfig({ skills: next })
                  }}
                />
                <span className="truncate">{skillName(skill)}</span>
              </label>
            ))}
          </div>
        ) : null}
      </div>

      <button
        type="button"
        className={
          'inline-flex items-center gap-1 rounded-sm border px-2 py-1 text-[11px] transition-colors ' +
          (session.config.thinking
            ? 'border-border bg-foreground/[0.05] text-foreground shadow-[inset_0_-2px_0_var(--ink)]'
            : 'border-border bg-card text-muted-foreground hover:border-foreground/25 hover:text-foreground')
        }
        aria-pressed={session.config.thinking}
        onClick={() => session.updateConfig({ thinking: !session.config.thinking })}
      >
        <BrainIcon className="size-3" />
        {t('ai.thinking')}
      </button>
      <button
        type="button"
        className={
          'inline-flex items-center gap-1 rounded-sm border px-2 py-1 text-[11px] transition-colors ' +
          (session.config.search
            ? 'border-border bg-foreground/[0.05] text-foreground shadow-[inset_0_-2px_0_var(--ink)]'
            : 'border-border bg-card text-muted-foreground hover:border-foreground/25 hover:text-foreground')
        }
        aria-pressed={session.config.search}
        onClick={() => session.updateConfig({ search: !session.config.search })}
      >
        <GlobeIcon className="size-3" />
        {t('ai.search')}
      </button>
      {needsKey ? (
        <button
          type="button"
          className="border-destructive/40 bg-destructive/5 text-destructive hover:bg-destructive/10 inline-flex items-center gap-1 rounded-sm border px-2 py-1 text-[11px]"
          onClick={onOpenSettings}
        >
          <KeyRoundIcon className="size-3" />
          {t('ai.keyMissing')}
        </button>
      ) : null}
      {session.running ? (
        <button
          type="button"
          className="text-muted-foreground hover:text-foreground ms-auto inline-flex items-center gap-1 text-[11px]"
          onClick={() => void session.stop()}
        >
          <Loader2Icon className="size-3 animate-spin" />
          {t('ai.stopping')}
        </button>
      ) : null}
      </div>
    </div>
  )
}

function SettingsPanel({ session, onClose }: { session: Session; onClose: () => void }) {
  const providers = session.bootstrap?.providers || []
  const [provider, setProvider] = useState(session.config.provider)
  const [keys, setKeys] = useState<Record<string, string>>(() => loadPrefs().keys)
  const [scope, setScope] = useState(String(session.bootstrap?.settings?.ai_context_scope || 'summary'))
  const [test, setTest] = useState('')
  const [testing, setTesting] = useState(false)
  const capabilities = providers.find((row) => row.id === provider)?.capabilities || []

  const save = () => {
    for (const [id, value] of Object.entries(keys)) session.saveProviderKey(id, value)
    void post('/settings', { key: 'ai_context_scope', value: scope }).catch(() => undefined)
    onClose()
  }

  const runTest = async () => {
    const row = providers.find((item) => item.id === provider)
    const model = loadPrefs().models[provider] || row?.models?.[0]?.id || ''
    setTesting(true)
    setTest('')
    try {
      const result = await post<{ text?: string; ok?: boolean }>(`/providers/${encodeURIComponent(provider)}/test`, {
        model,
        api_key: keys[provider] || '',
      })
      setTest(String(result.text || 'ok'))
    } catch (failure) {
      setTest((failure as Error).message)
    } finally {
      setTesting(false)
    }
  }

  return (
    <div
      data-slot="settings-panel"
      role="dialog"
      aria-modal="true"
      className="fixed inset-0 z-50 flex items-center justify-center bg-(--scrim)"
    >
      <div className="border-border bg-card flex w-[min(92vw,420px)] flex-col gap-3 rounded-lg border p-4 shadow-(--shadow)">
        <div className="flex items-center justify-between">
          <div className="text-sm font-medium">{t('ai.settings')}</div>
          <button type="button" className="hover:bg-foreground/[0.06] rounded-sm p-1" onClick={onClose}>
            <XIcon className="size-4" />
          </button>
        </div>
        <label className="flex flex-col gap-1 text-xs">
          <span className="text-muted-foreground">{t('ai.provider')}</span>
          <select
            className="border-border bg-background rounded-md border px-2 py-1.5 text-[13px]"
            value={provider}
            onChange={(event) => setProvider(event.target.value)}
          >
            {providers.map((row) => (
              <option key={row.id} value={row.id}>
                {providerName(row)}
              </option>
            ))}
          </select>
        </label>
        {providers.find((row) => row.id === provider)?.requires_key ? (
          <label className="flex flex-col gap-1 text-xs">
            <span className="text-muted-foreground">{t('ai.key')}</span>
            <input
              type="password"
              autoComplete="off"
              className="border-border bg-background rounded-sm border px-2 py-1.5 font-mono text-[12px]"
              value={keys[provider] || ''}
              onChange={(event) => setKeys((previous) => ({ ...previous, [provider]: event.target.value }))}
            />
          </label>
        ) : null}
        {capabilities.length ? (
          <div className="flex flex-col gap-1 text-xs">
            <span className="text-muted-foreground">{t('ai.permissionsTitle')}</span>
            <div className="flex flex-wrap gap-1">
              {capabilities.map((capability) => (
                <span
                  key={capability}
                  className="border-border text-muted-foreground rounded-sm border px-1.5 py-0.5 text-[10px]"
                >
                  {has(`ai.cap.${capability}`) ? t(`ai.cap.${capability}`) : capability}
                </span>
              ))}
            </div>
          </div>
        ) : null}
        <label className="flex flex-col gap-1 text-xs">
          <span className="text-muted-foreground">{t('ai.contextScope')}</span>
          <select
            className="border-border bg-background rounded-md border px-2 py-1.5 text-[13px]"
            value={scope}
            onChange={(event) => setScope(event.target.value)}
          >
            <option value="off">{t('ai.contextOff')}</option>
            <option value="summary">{t('ai.contextSummary')}</option>
            <option value="full">{t('ai.contextFull')}</option>
          </select>
        </label>
        <div className="flex items-center gap-2">
          <button
            type="button"
            className="border-border text-muted-foreground hover:text-foreground rounded-md border px-2 py-1 text-xs disabled:opacity-40"
            disabled={testing}
            onClick={() => void runTest()}
          >
            {testing ? <Loader2Icon className="size-3 animate-spin" /> : t('ai.test')}
          </button>
          <span className="text-muted-foreground min-w-0 flex-1 truncate text-xs">{test}</span>
        </div>
        <div className="flex justify-end gap-2">
          <button
            type="button"
            className="border-border text-muted-foreground rounded-md border px-3 py-1 text-xs"
            onClick={onClose}
          >
            {t('dialog.cancel')}
          </button>
          <button
            type="button"
            className="border-foreground bg-transparent text-foreground hover:bg-foreground/[0.06] rounded-md border px-3 py-1 text-xs"
            onClick={save}
          >
            {t('ai.save')}
          </button>
        </div>
      </div>
    </div>
  )
}
