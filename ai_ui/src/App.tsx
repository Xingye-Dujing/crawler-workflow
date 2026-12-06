import { useCallback, useEffect, useMemo, useState } from 'react'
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
  CircleHelpIcon,
  GlobeIcon,
  HistoryIcon,
  KeyRoundIcon,
  LayoutGridIcon,
  Maximize2Icon,
  Minimize2Icon,
  PinIcon,
  PlusIcon,
  SettingsIcon,
  SparklesIcon,
  XIcon,
} from 'lucide-react'

import { has, t } from './i18n'
import { loadPrefs, modelFor, savePrefs } from './prefs'
import { toThreadMessage, type Conversation } from './model'
import { thinkingCapable, useAiSession, type Provider, type Skill } from './useAiSession'
import { attachmentAdapter } from './attachments'
import { ReferenceChips, ReferencePicker } from './References'
import { MonitorsPanel, useMonitors } from './Monitors'
import { RecipeStrip } from './Recipes'
import { SessionContext, StudioContext, type StudioPreset } from './session-context'
import { SettingsPanel } from './Settings'
import { Studio } from './Studio'
import { useShell } from './DockFrame'
import { CommandBridge } from './CommandBridge'
import { CommandPalette } from './CommandPalette'
import { WorkspacePicker } from './WorkspacePicker'
import { Thread } from './components/assistant-ui/elements/thread.aui'
import { ThreadList } from './components/assistant-ui/elements/thread-list.aui'
import { ArchivedSessions } from './ArchivedSessions'
import { ApprovalToolUI, ArtifactToolUI, BrowserToolUI, PlanToolUI, QuestionToolUI, SubagentToolUI } from './ToolUIs'

const toolkit = defineToolkit({
  ask_user_question: { type: 'backend', display: 'standalone', render: QuestionToolUI },
  request_approval: { type: 'backend', display: 'standalone', render: ApprovalToolUI },
  present_artifact: { type: 'backend', display: 'standalone', render: ArtifactToolUI },
  update_plan: { type: 'backend', display: 'standalone', render: PlanToolUI },
  task: { type: 'backend', display: 'standalone', render: SubagentToolUI },
  browser_open: { type: 'backend', display: 'standalone', render: BrowserToolUI },
  browser_screenshot: { type: 'backend', display: 'standalone', render: BrowserToolUI },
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
  if (provider.label) return provider.label
  const key = provider.label_key || `ai.provider.${provider.id}`
  return has(key) ? t(key) : provider.id
}

function runtimeName(runtime: { id: string; label_key?: string }): string {
  if (runtime.label_key && has(runtime.label_key)) return t(runtime.label_key)
  const key = `ai.runtime.${runtime.id}`
  return has(key) ? t(key) : runtime.id
}

export default function App() {
  const session = useAiSession()
  const monitors = useMonitors(session)
  const shell = useShell()
  const [sessionsOpen, setSessionsOpen] = useState(() => loadPrefs().sessions)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [monitorsOpen, setMonitorsOpen] = useState(false)
  const [studioOpen, setStudioOpen] = useState(false)
  const [paletteOpen, setPaletteOpen] = useState(false)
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

  const active = session.conversations.find((row) => row.id === session.activeId)
  const provider = session.bootstrap?.providers?.find((row) => row.id === session.config.provider)
  const runtimeRow = session.bootstrap?.runtimes?.find((row) => row.id === session.config.runtime)
  const model = provider?.models?.find((row) => row.id === session.config.model)
  const runtimeModel = session.runtimeModels?.runtime === session.config.runtime
    ? session.runtimeModels.models.find((row) => row.id === session.config.model)
    : undefined
  const modelLabel = session.config.runtime
    ? runtimeModel?.label || session.config.model || t('ai.runtimeDefaultModel')
    : model?.label || model?.id || session.config.model || '—'
  const needsKey =
    !session.config.runtime && Boolean(provider?.requires_key) && !loadPrefs().keys[session.config.provider]

  const openSettings = useCallback(() => setSettingsOpen(true), [])
  const openStudio = useCallback((preset: StudioPreset) => {
    setStudioPreset(preset)
    setStudioOpen(true)
  }, [])
  const closeStudio = useCallback(() => {
    setStudioOpen(false)
    setStudioPreset(null)
  }, [])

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

  const Welcome = useMemo(
    () => () => (
      <div className="aui-stagger mx-auto flex max-w-md flex-col items-center gap-3 py-10 text-center">
        <SparklesIcon className="text-muted-foreground size-6" strokeWidth={1.2} />
        <div className="text-base font-medium">{t('ai.welcomeTitle')}</div>
        <p className="text-muted-foreground text-[13px] leading-6">{t('ai.welcomeBody')}</p>
        <div className="aui-stagger flex flex-wrap justify-center gap-2">
          {(session.bootstrap?.skills || []).slice(0, 4).map((skill) => (
            <button
              key={skill.id}
              type="button"
              className="border-border text-muted-foreground hover:text-foreground aui-press rounded-sm border px-3 py-1 text-xs"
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
    [session.bootstrap, session.config, session.running, session.references, session.quote, needsKey, openSettings],
  )

  return (
    <SessionContext.Provider value={session}>
      <StudioContext.Provider value={openStudio}>
      <AssistantRuntimeProvider runtime={runtime} config={config}>
        <CommandBridge onOpenStudio={openStudio} />
        <CommandPalette
          open={paletteOpen}
          onClose={() => setPaletteOpen(false)}
          onSessions={() => setSessionsOpen((open) => !open)}
          onSettings={() => setSettingsOpen(true)}
          onMonitors={() => setMonitorsOpen(true)}
          onStudio={() => openStudio({ tab: 'skills' })}
        />
        <div className="cixi-ai-root">
        <header className="border-border flex h-11 shrink-0 items-center gap-1.5 border-b px-2">
          <button
            type="button"
            className={
              'hover:bg-foreground/[0.06] rounded-md p-1.5 ' + (sessionsOpen ? 'bg-foreground/[0.06]' : '')
            }
            aria-label={t('ai.sessions')}
            aria-pressed={sessionsOpen}
            onClick={() =>
              setSessionsOpen((open) => {
                savePrefs({ sessions: !open })
                return !open
              })
            }
          >
            <HistoryIcon className="size-4" strokeWidth={1.4} />
          </button>
          {session.otherPending.length ? (
            <button
              type="button"
              className="hover:bg-foreground/[0.06] relative rounded-md p-1.5"
              aria-label={t('ai.questionTray')}
              title={
                session.otherPending[0]?.conversation_title ||
                t('ai.questionTray')
              }
              onClick={() => {
                const first = session.otherPending[0]?.conversation_id
                if (first) void session.openConversation(first)
              }}
            >
              <CircleHelpIcon className="size-4" strokeWidth={1.4} />
              <span className="aui-badge bg-(--accent) text-background absolute -end-0.5 -top-0.5 min-w-3 rounded-full px-0.5 text-center text-[9px] leading-3">
                {session.otherPending.length}
              </span>
            </button>
          ) : null}
          <button
            type="button"
            className="hover:bg-foreground/[0.06] relative rounded-md p-1.5"
            aria-label={t('ai.monitor.heading')}
            onClick={() => setMonitorsOpen(true)}
          >
            <BellIcon className="size-4" strokeWidth={1.4} />
            {monitors.events.length ? (
              <span className="aui-badge bg-(--accent) text-background absolute -end-0.5 -top-0.5 min-w-3 rounded-full px-0.5 text-center text-[9px] leading-3">
                {monitors.events.length}
              </span>
            ) : null}
          </button>
          <div className="min-w-0 flex-1 truncate text-[13px] font-medium">
            {active?.title || t('ai.title')}
          </div>
          <WorkspacePicker session={session} />
          <button
            type="button"
            className="text-muted-foreground hover:text-foreground border-border max-w-40 truncate rounded-md border px-2 py-1 text-xs"
            title={
              session.config.runtime
                ? `${runtimeName(runtimeRow || { id: session.config.runtime })} / ${modelLabel}`
                : `${providerName(provider || ({ id: session.config.provider } as Provider))} / ${modelLabel}`
            }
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
          {shell.mode === 'dock' ? (
            <>
              <button
                type="button"
                className={
                  'hover:bg-foreground/[0.06] rounded-md p-1.5 ' + (shell.pinned ? 'bg-foreground/[0.06]' : '')
                }
                aria-label={t(shell.pinned ? 'ai.pinOn' : 'ai.pinOff')}
                aria-pressed={shell.pinned}
                onClick={shell.togglePin}
              >
                <PinIcon className="size-4" strokeWidth={1.4} />
              </button>
              <button
                type="button"
                className="hover:bg-foreground/[0.06] rounded-md p-1.5"
                aria-label={t('ai.fullscreen')}
                aria-pressed={shell.full}
                onClick={shell.toggleFull}
              >
                {shell.full ? (
                  <Minimize2Icon className="size-4" strokeWidth={1.4} />
                ) : (
                  <Maximize2Icon className="size-4" strokeWidth={1.4} />
                )}
              </button>
              <button
                type="button"
                className="hover:bg-foreground/[0.06] rounded-md p-1.5"
                aria-label={t('ai.close')}
                onClick={shell.close}
              >
                <XIcon className="size-4" strokeWidth={1.4} />
              </button>
            </>
          ) : null}
        </header>

        {session.error ? (
          <div className="border-destructive/40 bg-destructive/5 text-destructive aui-enter relative flex items-start gap-2 overflow-hidden border-b px-3 py-2 text-xs">
            <span aria-hidden className="aui-rule pointer-events-none absolute inset-y-0 start-0 w-0.5 bg-current opacity-60" />
            <span className="flex-1 whitespace-pre-wrap">{session.error}</span>
            <button type="button" className="aui-press" onClick={() => session.clearError()} aria-label="dismiss">
              <XIcon className="size-3.5" />
            </button>
          </div>
        ) : null}

        <div className="cixi-ai-body">
          {sessionsOpen ? (
            <aside
              data-slot="ai-sessions"
              className="aui-slide-in border-border bg-card flex w-56 shrink-0 flex-col overflow-y-auto border-e p-2"
            >
              <ThreadList />
              <ArchivedSessions />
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
  const runtimes = session.bootstrap?.runtimes || []
  const provider = providers.find((row) => row.id === session.config.provider)
  const models = session.config.runtime
    ? session.runtimeModels?.runtime === session.config.runtime
      ? session.runtimeModels.models
      : []
    : provider?.models || []
  const runtimePending = Boolean(
    session.config.runtime &&
      (!session.runtimeModels ||
        session.runtimeModels.runtime !== session.config.runtime ||
        session.runtimeModels.loading),
  )
  const skills = session.bootstrap?.skills || []
  const capabilities = provider?.capabilities || []
  /* A provider without the capability must not offer a switch that would be refused by the server;
     a local model thinks too when its daemon says the model can. */
  const thinkingSupported = thinkingCapable(provider, session.config.model)
  const thinkingOn = session.config.thinking && thinkingSupported
  const searchOn = session.config.search && capabilities.includes('web_search')
  const [skillsOpen, setSkillsOpen] = useState(false)

  return (
    <div className="relative flex flex-col gap-1 px-1">
      <RecipeStrip session={session} />
      <ReferencePicker onPick={session.addReference} />
      <ReferenceChips rows={session.references} onRemove={session.removeReference} />
      {session.quote ? (
        <div
          data-slot="ai-quote-chip"
          className="border-border bg-card text-muted-foreground flex items-center gap-2 rounded-sm border px-2 py-1 text-[11px]"
        >
          <span className="shrink-0 font-mono text-[10px] uppercase tracking-wide">
            {t('ai.quote')}
          </span>
          <span className="text-foreground min-w-0 flex-1 truncate">{session.quote}</span>
          <button
            type="button"
            className="text-muted-foreground hover:text-foreground shrink-0 border-0 bg-transparent"
            aria-label={t('ai.close')}
            onClick={() => session.setQuote('')}
          >
            <XIcon className="size-3" />
          </button>
        </div>
      ) : null}
      <div className="flex flex-wrap items-center gap-1.5">
        <select
          data-slot="ai-provider"
          className="border-border bg-card text-muted-foreground hover:text-foreground hover:border-foreground/40 max-w-28 rounded-sm border px-2 py-1 text-[11px] outline-none"
          value={session.config.runtime ? `runtime:${session.config.runtime}` : `provider:${session.config.provider}`}
          onChange={(event) => {
            const value = event.target.value
            const prefs = loadPrefs()
            if (value.startsWith('runtime:')) {
              const id = value.slice('runtime:'.length)
              // A runtime owns its model: the picker starts empty and the CLI's own default is
              // used until the model list arrives.
              session.updateConfig({ runtime: id, scope: session.config.scope || 'read', provider: '', model: '' })
              return
            }
            const next = value.slice('provider:'.length)
            const row = providers.find((item) => item.id === next)
            session.updateConfig({
              runtime: '',
              provider: next,
              model: modelFor(row?.models, prefs.models[next] || ''),
            })
            if (row?.local_only) void session.loadModels(next)
          }}
        >
          {providers.map((row) => (
            <option key={row.id} value={`provider:${row.id}`}>
              {providerName(row)}
            </option>
          ))}
          {runtimes.length ? (
            <option disabled value="runtime:">
              ── {t('ai.runtime')} ──
            </option>
          ) : null}
          {runtimes.map((row) => (
            <option key={row.id} value={`runtime:${row.id}`} disabled={!row.available}>
              {runtimeName(row)}
              {row.available ? '' : ` · ${t('ai.runtimeNotInstalled')}`}
            </option>
          ))}
        </select>
        <select
          data-slot="ai-model"
          className="border-border bg-card text-muted-foreground hover:text-foreground hover:border-foreground/40 max-w-48 rounded-sm border px-2 py-1 text-[11px] outline-none"
          value={session.config.model}
          onChange={(event) => session.updateConfig({ model: event.target.value })}
          onPointerDown={() => {
            // Opening the list is the natural retry: a first probe can lose a race with another CLI
            // process and come back empty, and the panel would otherwise show only "default".
            const current = session.runtimeModels
            if (
              session.config.runtime &&
              (!current ||
                current.runtime !== session.config.runtime ||
                (!current.loading && current.models.length === 0))
            ) {
              void session.loadRuntimeModels(session.config.runtime, true)
            }
          }}
        >
          {session.config.runtime ? <option value="">{t('ai.runtimeDefaultModel')}</option> : null}
          {runtimePending ? (
            <option value="" disabled>
              {t('ai.runtimeModelsLoading')}
            </option>
          ) : null}
          {session.config.runtime &&
          session.runtimeModels?.runtime === session.config.runtime &&
          session.runtimeModels.error ? (
            <option value="" disabled>
              {session.runtimeModels.error}
            </option>
          ) : null}
          {!models.some((row) => row.id === session.config.model) && session.config.model ? (
            <option value={session.config.model}>{session.config.model}</option>
          ) : null}
          {models.map((row) => (
            <option key={row.id} value={row.id}>
              {row.label || row.id}
            </option>
          ))}
        </select>
        {session.config.runtime ? (
          <select
            data-slot="ai-runtime-scope"
            className="border-border bg-card text-muted-foreground hover:text-foreground hover:border-foreground/40 max-w-32 rounded-sm border px-2 py-1 text-[11px] outline-none"
            value={session.config.scope}
            title={t(`ai.runtimeScopeHint.${session.config.scope}`)}
            aria-label={t('ai.runtimeScope')}
            onChange={(event) => session.updateConfig({ scope: event.target.value })}
          >
            {['read', 'project', 'full'].map((scope) => (
              <option key={scope} value={scope}>
                {t(`ai.runtimeScope.${scope}`)}
              </option>
            ))}
          </select>
        ) : null}

      <div className="relative">
        <button
          type="button"
          aria-pressed={session.config.mode === 'plan'}
          title={t('ai.modeHint')}
          className={
            'inline-flex items-center gap-1 rounded-sm border px-2 py-1 text-[11px] transition-colors ' +
            (session.config.mode === 'plan'
              ? 'border-border bg-foreground/[0.05] text-foreground shadow-[inset_0_-2px_0_var(--ink)]'
              : 'border-border bg-card text-muted-foreground hover:border-foreground/25 hover:text-foreground')
          }
          onClick={() => void session.setMode(session.config.mode === 'plan' ? 'build' : 'plan')}
        >
          {t('ai.mode')}: {t(session.config.mode === 'plan' ? 'ai.modePlan' : 'ai.modeBuild')}
        </button>
      </div>

      <div className="relative">
        <button
          type="button"
          className="border-border bg-card text-muted-foreground hover:text-foreground hover:border-foreground/40 inline-flex items-center gap-1 rounded-sm border px-2 py-1 text-[11px] disabled:cursor-not-allowed disabled:opacity-40"
          disabled={Boolean(session.config.runtime)}
          title={session.config.runtime ? t('ai.runtimeHintSkills') : undefined}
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
          'inline-flex items-center gap-1 rounded-sm border px-2 py-1 text-[11px] transition-colors disabled:cursor-not-allowed disabled:opacity-40 ' +
          (thinkingOn
            ? 'border-border bg-foreground/[0.05] text-foreground shadow-[inset_0_-2px_0_var(--ink)]'
            : 'border-border bg-card text-muted-foreground hover:border-foreground/25 hover:text-foreground')
        }
        aria-pressed={thinkingOn}
        disabled={!thinkingSupported}
        onClick={() => session.updateConfig({ thinking: !session.config.thinking })}
      >
        <BrainIcon className="size-3" />
        {t('ai.thinking')}
      </button>
      <button
        type="button"
        className={
          'inline-flex items-center gap-1 rounded-sm border px-2 py-1 text-[11px] transition-colors disabled:cursor-not-allowed disabled:opacity-40 ' +
          (searchOn
            ? 'border-border bg-foreground/[0.05] text-foreground shadow-[inset_0_-2px_0_var(--ink)]'
            : 'border-border bg-card text-muted-foreground hover:border-foreground/25 hover:text-foreground')
        }
        aria-pressed={searchOn}
        disabled={!capabilities.includes('web_search')}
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
        <span role="status" className="text-muted-foreground ms-auto inline-flex items-center gap-1.5 text-[11px]">
          <span aria-hidden className="aui-trace text-foreground/45" />
          <span className="shimmer [--shimmer-speed:90]">{session.stopping ? t('ai.stopping') : t('ai.answering')}</span>
        </span>
      ) : null}
      </div>
    </div>
  )
}

/* ─── The rest of the session ui lives in its own modules ─────────────────── */

