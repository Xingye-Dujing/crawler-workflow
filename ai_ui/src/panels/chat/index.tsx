/* The conversation: the island's home panel, rendered by the shell and kept mounted while another
 * panel is open so a streaming turn never loses its place. */
import { useEffect, useMemo, useRef, useState } from 'react'
import {
  BrainIcon,
  ChevronDownIcon,
  GlobeIcon,
  KeyRoundIcon,
  XIcon,
} from 'lucide-react'

import { has, t } from '../../i18n'
import { loadPrefs, modelFor } from '../../prefs'
import { ActivityIndicator } from '../../ActivityStatus'
import { RecipeStrip } from '../../Recipes'
import { ReferenceChips, ReferencePicker } from '../../References'
import { Thread } from '../../components/assistant-ui/elements/thread.aui'
import { useSession } from '../../session-context'
import { usePanelStore } from '../../shell/store'
import { thinkingCapable, type Provider, type Skill } from '../../useAiSession'
import type { PanelProps } from '../../shell/types'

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

/** The empty transcript. A component, not a memo: the thread reads it through a context whose value
 *  changes on every render, and a new component IDENTITY would unmount the composer under the
 *  reader (a streamed token is one render). */
function Welcome() {
  const session = useSession()
  return (
    <div className="aui-stagger mx-auto flex max-w-md flex-col items-center gap-3 py-10 text-center">
      <SparkIcon />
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
  )
}

/** The composer's controls. Module-level and context-fed for the same reason as `Welcome`. */
function ChatComposerBar() {
  const session = useSession()
  const openPanel = usePanelStore((state) => state.open)
  const needsKey = useMemo(
    () =>
      !session.config.runtime &&
      Boolean(session.bootstrap?.providers?.find((row) => row.id === session.config.provider)?.requires_key) &&
      !loadPrefs().keys[session.config.provider],
    // `session.bootstrap` is stable across a turn; a token must not read/parse localStorage again.
    [session.bootstrap, session.config.provider, session.config.runtime, session.keysVersion],
  )
  return <ComposerControls session={session} needsKey={needsKey} onOpenSettings={() => openPanel('settings')} />
}

const CHAT_COMPONENTS = { Welcome, ComposerBar: ChatComposerBar, Indicator: ActivityIndicator }

export default function ChatPanel(_props: PanelProps) {
  return <Thread components={CHAT_COMPONENTS} autoFocus />
}

function SparkIcon() {
  return (
    <svg viewBox="0 0 24 24" className="text-muted-foreground size-6" fill="none" stroke="currentColor" strokeWidth="1.2">
      <path d="M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z" />
    </svg>
  )
}

function ComposerControls({
  session,
  needsKey,
  onOpenSettings,
}: {
  session: PanelProps['session']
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
  const skillsRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!skillsOpen) return undefined
    const onDown = (event: PointerEvent) => {
      if (skillsRef.current?.contains(event.target as Node)) return
      setSkillsOpen(false)
    }
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape') return
      event.preventDefault()
      setSkillsOpen(false)
    }
    document.addEventListener('pointerdown', onDown, true)
    document.addEventListener('keydown', onKey, true)
    return () => {
      document.removeEventListener('pointerdown', onDown, true)
      document.removeEventListener('keydown', onKey, true)
    }
  }, [skillsOpen])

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
          <span className="shrink-0 font-mono text-[10px] uppercase tracking-wide">{t('ai.quote')}</span>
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

        <div className="relative" ref={skillsRef}>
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
      </div>
    </div>
  )
}
