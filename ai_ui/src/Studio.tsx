/* The studio: this account's skills, memories, plugins and Python scripts.
 *
 * Every list and verdict is the server's (`/skills`, `/memories`, `/plugins`, `/python/*`); this
 * module only paints them and sends the user's edit. A built-in is read-only: the editor offers a
 * fork instead of a save, because data must never overwrite code.
 */
import { useCallback, useEffect, useMemo, useState } from 'react'
import { Loader2Icon, XIcon } from 'lucide-react'

import { del, json, post } from './api'
import { has, t } from './i18n'
import type { Session } from './useAiSession'
import type { Artifact } from './model'
import type { StudioPreset } from './session-context'

type Tab = 'skills' | 'memory' | 'python' | 'plugins' | 'artifacts'

type StudioSkill = {
  id: string
  name?: string
  name_key?: string
  description?: string
  description_key?: string
  prompt?: string
  context?: string[]
  tools?: string[]
  suggested?: string[]
  ask_policy?: string
  builtin?: boolean
  available?: boolean
  why_not_text?: string
  local_only?: boolean
}

type Memory = { id: string; text: string }

type Plugin = {
  id: string
  enabled: boolean
  manifest?: {
    name?: string
    version?: string
    description?: string
    permissions?: string[]
    kind?: string
    source?: string
  }
}

type PythonStatus = {
  enabled?: boolean
  report?: { available?: boolean; version?: string; path?: string }
  install?: { supported?: boolean }
}

type Script = { id: string; name: string; description?: string; code?: string; builtin?: boolean; version?: number }

type Draft = {
  id: string
  name: string
  description: string
  prompt: string
  context: string[]
  tools: string[]
  suggested: string
  ask_policy: string
  builtin: boolean
}

const input =
  'border-border bg-background w-full rounded-sm border px-2 py-1 text-[12px] outline-none focus:border-foreground/40'
const label = 'text-muted-foreground flex flex-col gap-1 text-[11px]'
const smallButton = 'border-border text-muted-foreground hover:text-foreground rounded-sm border px-2 py-1 text-[11px]'
const primaryButton =
  'border-foreground text-foreground hover:bg-foreground/[0.06] rounded-sm border px-2 py-1 text-[11px]'

function skillName(skill: StudioSkill): string {
  if (skill.name) return skill.name
  const key = skill.name_key || `ai.skill.${skill.id}.name`
  return has(key) ? t(key) : skill.id
}

function skillDescription(skill: StudioSkill): string {
  if (skill.description) return skill.description
  return skill.description_key && has(skill.description_key) ? t(skill.description_key) : ''
}

function toDraft(skill?: StudioSkill): Draft {
  return {
    id: skill?.id || '',
    name: skill?.name || '',
    description: skill?.description || '',
    prompt: skill?.prompt || '',
    context: [...(skill?.context || [])],
    tools: [...(skill?.tools || [])],
    suggested: (skill?.suggested || []).join('\n'),
    ask_policy: skill?.ask_policy || 'auto',
    builtin: Boolean(skill?.builtin),
  }
}

export function Studio({
  session,
  preset,
  onClose,
}: {
  session: Session
  preset?: StudioPreset | null
  onClose: () => void
}) {
  const [tab, setTab] = useState<Tab>(preset?.tab ?? 'skills')
  const [skills, setSkills] = useState<StudioSkill[]>([])
  const [memories, setMemories] = useState<Memory[]>([])
  const [memoryLimit, setMemoryLimit] = useState(0)
  const [plugins, setPlugins] = useState<Plugin[]>([])
  const [scripts, setScripts] = useState<Script[]>([])
  const [python, setPython] = useState<PythonStatus | null>(null)
  const [artifacts, setArtifacts] = useState<(Artifact & { status?: string })[]>([])
  const [error, setError] = useState('')

  const loadSkills = useCallback(async () => {
    try {
      const payload = await json<{ skills?: StudioSkill[] }>('/skills')
      setSkills(payload.skills || [])
    } catch (failure) {
      setError((failure as Error).message)
    }
  }, [])

  const loadMemories = useCallback(async () => {
    try {
      const payload = await json<{ memories?: Memory[]; limit?: number }>('/memories')
      setMemories(payload.memories || [])
      setMemoryLimit(Number(payload.limit || 0))
    } catch (failure) {
      setError((failure as Error).message)
    }
  }, [])

  const loadPlugins = useCallback(async () => {
    try {
      const payload = await json<{ plugins?: Plugin[] }>('/plugins')
      setPlugins(payload.plugins || [])
    } catch (failure) {
      setError((failure as Error).message)
    }
  }, [])

  const loadPython = useCallback(async () => {
    try {
      const [status, listing] = await Promise.all([
        json<PythonStatus>('/python/status'),
        json<{ scripts?: Script[] }>('/python/scripts'),
      ])
      setPython(status)
      setScripts(listing.scripts || [])
    } catch (failure) {
      setError((failure as Error).message)
    }
  }, [])

  const loadArtifacts = useCallback(async () => {
    try {
      const query = session.activeId
        ? `?conversation_id=${encodeURIComponent(session.activeId)}`
        : ''
      const payload = await json<{ artifacts?: (Artifact & { status?: string })[] }>(`/artifacts${query}`)
      setArtifacts(payload.artifacts || [])
    } catch (failure) {
      setError((failure as Error).message)
    }
  }, [session.activeId])

  useEffect(() => {
    if (tab === 'skills') void loadSkills()
    if (tab === 'memory') void loadMemories()
    if (tab === 'plugins') void loadPlugins()
    if (tab === 'python') void loadPython()
    if (tab === 'artifacts') void loadArtifacts()
  }, [tab, loadSkills, loadMemories, loadPlugins, loadPython, loadArtifacts])

  const tabs: [Tab, string][] = [
    ['skills', t('ai.tabSkills')],
    ['memory', t('ai.tabMemory')],
    ['python', t('ai.tabPython')],
    ['plugins', t('ai.tabPlugins')],
    ['artifacts', t('ai.tabArtifacts')],
  ]

  return (
    <div
      data-slot="studio"
      role="dialog"
      aria-modal="true"
      aria-label={t('ai.studioTitle')}
      className="aui-fade-in fixed inset-0 z-50 flex items-center justify-center bg-(--scrim)"
    >
      <div className="border-border bg-card aui-enter flex max-h-[88vh] w-[min(94vw,760px)] flex-col rounded-lg border shadow-(--shadow)">
        <div className="border-border flex shrink-0 items-center gap-2 border-b px-3 py-2">
          <div className="min-w-0 flex-1">
            <div className="text-[13px] font-medium">{t('ai.studioTitle')}</div>
          </div>
          <button
            type="button"
            className="hover:bg-foreground/[0.06] rounded-sm p-1"
            aria-label={t('ai.close')}
            onClick={onClose}
          >
            <XIcon className="size-4" />
          </button>
        </div>
        <nav className="border-border flex shrink-0 gap-1 border-b px-2 py-1.5">
          {tabs.map(([id, text]) => (
            <button
              key={id}
              type="button"
              className={
                'rounded-sm px-2 py-1 text-[12px] ' +
                (tab === id ? 'bg-foreground/[0.06] text-foreground' : 'text-muted-foreground hover:text-foreground')
              }
              aria-pressed={tab === id}
              onClick={() => setTab(id)}
            >
              {text}
            </button>
          ))}
        </nav>
        {error ? (
          <div className="border-destructive/40 bg-destructive/5 text-destructive flex items-start gap-2 border-b px-3 py-1.5 text-[11px]">
            <span className="flex-1 whitespace-pre-wrap">{error}</span>
            <button type="button" onClick={() => setError('')} aria-label={t('ai.close')}>
              <XIcon className="size-3.5" />
            </button>
          </div>
        ) : null}
        <div className="min-h-0 flex-1 overflow-y-auto p-3">
          {tab === 'skills' ? (
            <SkillsTab session={session} skills={skills} reload={loadSkills} initial={preset?.skill} />
          ) : null}
          {tab === 'memory' ? (
            <MemoryTab
              rows={memories}
              limit={memoryLimit}
              reload={loadMemories}
              onError={setError}
            />
          ) : null}
          {tab === 'python' ? (
            <PythonTab status={python} scripts={scripts} reload={loadPython} onError={setError} />
          ) : null}
          {tab === 'plugins' ? (
            <PluginsTab
              rows={plugins}
              reload={loadPlugins}
              onError={setError}
              initialManifest={preset?.manifest}
            />
          ) : null}
          {tab === 'artifacts' ? <ArtifactsTab rows={artifacts} /> : null}
        </div>
      </div>
    </div>
  )
}

/* ─── Artifacts (the conversation's proposal ledger) ─────────────────────── */

function ArtifactsTab({ rows }: { rows: (Artifact & { status?: string })[] }) {
  if (!rows.length) {
    return <p className="text-muted-foreground text-[12px]">{t('ai.artifactsEmpty')}</p>
  }
  return (
    <div data-slot="studio-artifacts" className="flex flex-col gap-2">
      <p className="text-muted-foreground text-[11px]">{t('ai.artifactApplyInChat')}</p>
      {rows.map((row, index) => {
        const kind = String(row.kind || '')
        const kindKey = `ai.artifactKind.${kind}`
        const title = String(row.title || row.summary || kind || 'artifact')
        return (
          <div
            key={String(row.id || index)}
            className="border-border bg-card flex flex-col gap-1 rounded-md border p-2.5"
          >
            <div className="flex min-w-0 items-baseline gap-2">
              <span className="text-muted-foreground shrink-0 font-mono text-[10px] uppercase tracking-wide">
                {has(kindKey) ? t(kindKey) : kind || 'artifact'}
              </span>
              <span className="min-w-0 flex-1 truncate text-[12.5px]">{title}</span>
              <span className="text-muted-foreground shrink-0 text-[10px]">
                {row.status === 'applied' ? t('ai.artifactApplied') : t('ai.artifactProposed')}
              </span>
            </div>
            {row.summary && row.summary !== title ? (
              <p className="text-muted-foreground line-clamp-2 text-[11px]">{row.summary}</p>
            ) : null}
          </div>
        )
      })}
    </div>
  )
}

/* ─── Skills ─────────────────────────────────────────────────────────────── */

function SkillsTab({
  session,
  skills,
  reload,
  initial,
}: {
  session: Session
  skills: StudioSkill[]
  reload: () => Promise<void>
  initial?: Record<string, unknown>
}) {
  const [draft, setDraft] = useState<Draft | null>(initial ? toDraft(initial as StudioSkill) : null)
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const sources = session.bootstrap?.context_sources || []
  const tools = useMemo(
    () => (session.bootstrap?.tools || []).map((tool) => tool.name).filter(Boolean),
    [session.bootstrap],
  )

  const save = async () => {
    if (!draft) return
    setBusy(true)
    setStatus('')
    try {
      await post('/skills', {
        id: draft.id.trim(),
        name: draft.name.trim(),
        description: draft.description.trim(),
        prompt: draft.prompt,
        context: draft.context,
        tools: draft.tools,
        suggested: draft.suggested
          .split('\n')
          .map((row) => row.trim())
          .filter(Boolean),
        ask_policy: draft.ask_policy,
        builtin: false,
      })
      setDraft(null)
      await reload()
      await session.refreshSkills()
    } catch (failure) {
      setStatus((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const fork = async (id: string) => {
    setBusy(true)
    setStatus('')
    try {
      const payload = await post<{ skill?: StudioSkill }>(`/skills/${encodeURIComponent(id)}/fork`)
      await reload()
      await session.refreshSkills()
      if (payload.skill) setDraft(toDraft(payload.skill))
    } catch (failure) {
      setStatus((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const remove = async (id: string) => {
    setBusy(true)
    setStatus('')
    try {
      await del(`/skills/${encodeURIComponent(id)}`)
      await reload()
      await session.refreshSkills()
    } catch (failure) {
      setStatus((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex flex-col gap-3" data-slot="studio-skills">
      <div className="flex items-center gap-2">
        <span className="text-muted-foreground flex-1 text-[11px]">{t('ai.skillEditorHint')}</span>
        <button type="button" className={primaryButton} onClick={() => setDraft(toDraft())}>
          {t('ai.newSkill')}
        </button>
      </div>
      {status ? <p className="text-destructive text-[11px]">{status}</p> : null}
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {skills.map((skill) => (
          <article
            key={skill.id}
            className={
              'border-border flex flex-col gap-1 rounded-sm border p-2 ' +
              (skill.available === false ? 'opacity-60' : '')
            }
          >
            <div className="flex items-center gap-2">
              <strong className="min-w-0 flex-1 truncate text-[12px]">{skillName(skill)}</strong>
              <span className="border-border text-muted-foreground rounded-sm border px-1 text-[10px]">
                {t(skill.builtin ? 'ai.builtin' : 'ai.userSkill')}
              </span>
            </div>
            <p className="text-muted-foreground line-clamp-2 text-[11px]">{skillDescription(skill)}</p>
            {skill.available === false ? (
              <p className="text-destructive text-[11px]">{skill.why_not_text || t('ai.skillUnavailable')}</p>
            ) : null}
            <div className="mt-auto flex flex-wrap gap-1 pt-1">
              <button type="button" className={smallButton} disabled={busy} onClick={() => void fork(skill.id)}>
                {t('ai.fork')}
              </button>
              {!skill.builtin ? (
                <>
                  <button
                    type="button"
                    className={smallButton}
                    onClick={() => setDraft(toDraft(skill))}
                  >
                    {t('ai.edit')}
                  </button>
                  <button
                    type="button"
                    className="text-destructive border-destructive/40 hover:bg-destructive/5 rounded-sm border px-2 py-1 text-[11px]"
                    disabled={busy}
                    onClick={() => void remove(skill.id)}
                  >
                    {t('ai.delete')}
                  </button>
                </>
              ) : null}
            </div>
          </article>
        ))}
      </div>
      {draft ? (
        <section className="border-border bg-background flex flex-col gap-2 rounded-sm border p-3">
          <h3 className="text-[12px] font-medium">
            {draft.id && draft.builtin ? t('ai.fork') : draft.id ? t('ai.edit') : t('ai.newSkill')}
          </h3>
          <label className={label}>
            <span>{t('ai.skillId')}</span>
            <input
              className={input}
              value={draft.id}
              disabled={draft.builtin}
              placeholder="my.skill"
              onChange={(event) => setDraft({ ...draft, id: event.target.value })}
            />
          </label>
          <label className={label}>
            <span>{t('ai.skillName')}</span>
            <input
              className={input}
              value={draft.name}
              onChange={(event) => setDraft({ ...draft, name: event.target.value })}
            />
          </label>
          <label className={label}>
            <span>{t('ai.skillDescription')}</span>
            <input
              className={input}
              value={draft.description}
              onChange={(event) => setDraft({ ...draft, description: event.target.value })}
            />
          </label>
          <label className={label}>
            <span>{t('ai.skillPrompt')}</span>
            <textarea
              className={input + ' font-mono leading-5'}
              rows={6}
              value={draft.prompt}
              onChange={(event) => setDraft({ ...draft, prompt: event.target.value })}
            />
          </label>
          {sources.length ? (
            <fieldset className={label}>
              <legend>{t('ai.skillContext')}</legend>
              <div className="flex flex-wrap gap-2">
                {sources.map((source) => (
                  <label key={source} className="flex items-center gap-1 text-[11px]">
                    <input
                      type="checkbox"
                      checked={draft.context.includes(source)}
                      onChange={(event) =>
                        setDraft({
                          ...draft,
                          context: event.target.checked
                            ? [...draft.context, source]
                            : draft.context.filter((row) => row !== source),
                        })
                      }
                    />
                    {has(`ai.contextSource.${source}`) ? t(`ai.contextSource.${source}`) : source}
                  </label>
                ))}
              </div>
            </fieldset>
          ) : null}
          {tools.length ? (
            <fieldset className={label}>
              <legend>{t('ai.skillTools')}</legend>
              <div className="flex max-h-32 flex-wrap gap-2 overflow-y-auto">
                {tools.map((tool) => (
                  <label key={tool} className="flex items-center gap-1 font-mono text-[10px]">
                    <input
                      type="checkbox"
                      checked={draft.tools.includes(tool)}
                      onChange={(event) =>
                        setDraft({
                          ...draft,
                          tools: event.target.checked
                            ? [...draft.tools, tool]
                            : draft.tools.filter((row) => row !== tool),
                        })
                      }
                    />
                    {tool}
                  </label>
                ))}
              </div>
            </fieldset>
          ) : null}
          <label className={label}>
            <span>{t('ai.skillSuggested')}</span>
            <textarea
              className={input}
              rows={2}
              value={draft.suggested}
              onChange={(event) => setDraft({ ...draft, suggested: event.target.value })}
            />
          </label>
          <label className={label}>
            <span>{t('ai.skillAskPolicy')}</span>
            <select
              className={input}
              value={draft.ask_policy}
              onChange={(event) => setDraft({ ...draft, ask_policy: event.target.value })}
            >
              {(['auto', 'always', 'never'] as const).map((value) => (
                <option key={value} value={value}>
                  {t({ auto: 'ai.askAuto', always: 'ai.askAlways', never: 'ai.askNever' }[value])}
                </option>
              ))}
            </select>
          </label>
          <div className="flex items-center gap-2">
            {draft.builtin ? (
              <button type="button" className={primaryButton} disabled={busy} onClick={() => void fork(draft.id)}>
                {t('ai.fork')}
              </button>
            ) : (
              <button type="button" className={primaryButton} disabled={busy} onClick={() => void save()}>
                {busy ? <Loader2Icon className="inline size-3 animate-spin" /> : null} {t('ai.save')}
              </button>
            )}
            <button type="button" className={smallButton} onClick={() => setDraft(null)}>
              {t('ai.close')}
            </button>
          </div>
        </section>
      ) : null}
      {skills.length === 0 ? <p className="text-muted-foreground text-[11px]">{t('ai.skillLoading')}</p> : null}
    </div>
  )
}

/* ─── Memory ─────────────────────────────────────────────────────────────── */

function MemoryTab({
  rows,
  limit,
  reload,
  onError,
}: {
  rows: Memory[]
  limit: number
  reload: () => Promise<void>
  onError: (message: string) => void
}) {
  const [text, setText] = useState('')
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)

  const add = async () => {
    const value = text.trim()
    if (!value) return
    setBusy(true)
    setStatus('')
    try {
      const payload = await post<{ duplicate?: boolean }>('/memories', { text: value })
      setText('')
      setStatus(t(payload.duplicate ? 'ai.memoryDuplicate' : 'ai.memorySaved'))
      await reload()
    } catch (failure) {
      setStatus((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const remove = async (id: string) => {
    setBusy(true)
    try {
      await del(`/memories/${encodeURIComponent(id)}`)
      await reload()
    } catch (failure) {
      onError((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex flex-col gap-2" data-slot="studio-memory">
      <div className="flex items-center gap-2">
        <span className="text-muted-foreground flex-1 text-[11px]">{t('ai.memoryHint')}</span>
        <span className="border-border text-muted-foreground rounded-sm border px-1.5 text-[10px]">
          {limit ? t('ai.memoryCount', { n: rows.length, limit }) : String(rows.length)}
        </span>
      </div>
      {rows.length ? (
        rows.map((row) => (
          <article key={row.id} className="border-border flex items-start gap-2 rounded-sm border p-2">
            <p className="min-w-0 flex-1 text-[12px] break-words whitespace-pre-wrap">{row.text}</p>
            <button
              type="button"
              className="text-destructive border-destructive/40 hover:bg-destructive/5 rounded-sm border px-2 py-0.5 text-[10px]"
              disabled={busy}
              onClick={() => void remove(row.id)}
            >
              {t('ai.delete')}
            </button>
          </article>
        ))
      ) : (
        <p className="text-muted-foreground text-[11px]">{t('ai.memoryEmpty')}</p>
      )}
      <section className="border-border bg-background flex flex-col gap-2 rounded-sm border p-3">
        <h3 className="text-[12px] font-medium">{t('ai.memoryAdd')}</h3>
        <textarea
          className={input}
          rows={3}
          value={text}
          placeholder={t('ai.memoryPlaceholder')}
          onChange={(event) => setText(event.target.value)}
        />
        <div className="flex items-center gap-2">
          <button type="button" className={primaryButton} disabled={busy} onClick={() => void add()}>
            {t('ai.memorySave')}
          </button>
          <span className="text-muted-foreground min-w-0 flex-1 truncate text-[11px]">{status}</span>
        </div>
      </section>
    </div>
  )
}

/* ─── Plugins ────────────────────────────────────────────────────────────── */

function PluginsTab({
  rows,
  reload,
  onError,
  initialManifest,
}: {
  rows: Plugin[]
  reload: () => Promise<void>
  onError: (message: string) => void
  initialManifest?: string
}) {
  const [manifest, setManifest] = useState(initialManifest ?? '')
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)

  const install = async () => {
    setBusy(true)
    setStatus('')
    try {
      const payload = JSON.parse(manifest || '{}') as Record<string, unknown>
      await post('/plugins', payload)
      setManifest('')
      await reload()
      setStatus(t('ai.saved'))
    } catch (failure) {
      setStatus((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const toggle = async (row: Plugin) => {
    setBusy(true)
    try {
      await post(`/plugins/${encodeURIComponent(row.id)}/enable`, { enabled: !row.enabled })
      await reload()
    } catch (failure) {
      onError((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const remove = async (id: string) => {
    setBusy(true)
    try {
      await del(`/plugins/${encodeURIComponent(id)}`)
      await reload()
    } catch (failure) {
      onError((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex flex-col gap-2" data-slot="studio-plugins">
      <span className="text-muted-foreground text-[11px]">{t('ai.pluginWarning')}</span>
      {rows.length ? (
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {rows.map((row) => {
            const info = row.manifest || {}
            return (
              <article key={row.id} className="border-border flex flex-col gap-1 rounded-sm border p-2">
                <div className="flex items-center gap-2">
                  <strong className="min-w-0 flex-1 truncate text-[12px]">{info.name || row.id}</strong>
                  <span className="border-border text-muted-foreground rounded-sm border px-1 text-[10px]">
                    {info.version || info.kind || ''}
                  </span>
                </div>
                <p className="text-muted-foreground line-clamp-2 text-[11px]">{info.description || ''}</p>
                <div className="flex flex-wrap gap-1">
                  {(info.permissions || []).map((permission) => (
                    <span key={permission} className="border-border text-muted-foreground rounded-sm border px-1 text-[10px]">
                      {permission}
                    </span>
                  ))}
                </div>
                <div className="mt-auto flex gap-1 pt-1">
                  <button type="button" className={smallButton} disabled={busy} onClick={() => void toggle(row)}>
                    {t(row.enabled ? 'ai.pluginDisabled' : 'ai.pluginEnabled')}
                  </button>
                  <button
                    type="button"
                    className="text-destructive border-destructive/40 hover:bg-destructive/5 rounded-sm border px-2 py-1 text-[11px]"
                    disabled={busy}
                    onClick={() => void remove(row.id)}
                  >
                    {t('ai.pluginRemove')}
                  </button>
                </div>
              </article>
            )
          })}
        </div>
      ) : (
        <p className="text-muted-foreground text-[11px]">{t('ai.pluginEmpty')}</p>
      )}
      <section className="border-border bg-background flex flex-col gap-2 rounded-sm border p-3">
        <h3 className="text-[12px] font-medium">{t('ai.pluginInstall')}</h3>
        <p className="text-muted-foreground text-[11px]">{t('ai.installHint')}</p>
        <textarea
          className={input + ' font-mono leading-5'}
          rows={8}
          value={manifest}
          placeholder={`{
  "id": "my.pack",
  "version": "1.0.0",
  "api": 1,
  "kind": "skill-pack",
  "permissions": ["read:docs"],
  "skills": []
}`}
          onChange={(event) => setManifest(event.target.value)}
        />
        <div className="flex items-center gap-2">
          <button type="button" className={primaryButton} disabled={busy} onClick={() => void install()}>
            {t('ai.pluginInstallBtn')}
          </button>
          <span className="text-muted-foreground min-w-0 flex-1 truncate text-[11px]">{status}</span>
        </div>
      </section>
    </div>
  )
}

/* ─── Python ─────────────────────────────────────────────────────────────── */

function PythonTab({
  status,
  scripts,
  reload,
  onError,
}: {
  status: PythonStatus | null
  scripts: Script[]
  reload: () => Promise<void>
  onError: (message: string) => void
}) {
  const [draft, setDraft] = useState<Script | null>(null)
  const [runId, setRunId] = useState('')
  const [rowsJson, setRowsJson] = useState('[{"text":"hello"}]')
  const [argsJson, setArgsJson] = useState('{}')
  const [output, setOutput] = useState('')
  const [statusLine, setStatusLine] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!runId && scripts.length) setRunId(scripts[0].id)
  }, [runId, scripts])

  const report = status?.report || {}

  const edit = async (id: string) => {
    setBusy(true)
    try {
      const payload = await json<{ script?: Script }>(`/python/scripts/${encodeURIComponent(id)}`)
      setDraft(payload.script || null)
    } catch (failure) {
      onError((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const save = async () => {
    if (!draft) return
    setBusy(true)
    setStatusLine('')
    try {
      await post('/python/scripts', {
        id: draft.id.trim(),
        name: draft.name.trim(),
        description: draft.description || '',
        code: draft.code || '',
      })
      setDraft(null)
      await reload()
      setStatusLine(t('ai.saved'))
    } catch (failure) {
      setStatusLine((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const fork = async (id: string) => {
    setBusy(true)
    try {
      const payload = await post<{ script?: Script }>(`/python/scripts/${encodeURIComponent(id)}/fork`, {
        id: `${id}_mine`,
      })
      await reload()
      setDraft(payload.script || null)
    } catch (failure) {
      onError((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const remove = async (id: string) => {
    setBusy(true)
    try {
      await del(`/python/scripts/${encodeURIComponent(id)}`)
      await reload()
    } catch (failure) {
      onError((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const run = async () => {
    let rows: unknown
    let args: unknown
    try {
      rows = JSON.parse(rowsJson || '[]')
      args = JSON.parse(argsJson || '{}')
    } catch {
      setOutput(t('ai.pythonBadJson'))
      return
    }
    setOutput(t('ai.pythonRunning'))
    try {
      const payload = await post<{ rows?: unknown; sample?: unknown; stderr?: string; duration_ms?: number }>(
        '/python/run',
        { script_id: runId, rows, args, max_rows: 200 },
      )
      setOutput(
        JSON.stringify(
          { rows: payload.rows, sample: payload.sample, stderr: payload.stderr, duration_ms: payload.duration_ms },
          null,
          2,
        ),
      )
    } catch (failure) {
      setOutput((failure as Error).message)
    }
  }

  const install = async () => {
    setBusy(true)
    try {
      await post('/python/install', { allow_download: true })
      await reload()
      setStatusLine(t('ai.pythonInstalled'))
    } catch (failure) {
      onError((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex flex-col gap-2" data-slot="studio-python">
      <div className="flex flex-wrap items-center gap-1">
        <span className="border-border text-muted-foreground rounded-sm border px-1.5 py-0.5 text-[10px]">
          {report.available ? `${report.version || '?'} · ${report.path || ''}` : t('ai.pythonMissing')}
        </span>
        <span className="border-border text-muted-foreground rounded-sm border px-1.5 py-0.5 text-[10px]">
          {status?.enabled ? t('ai.pythonOn') : t('ai.pythonOff')}
        </span>
        {!report.available && status?.install?.supported ? (
          <button type="button" className={smallButton} disabled={busy} onClick={() => void install()}>
            {t('ai.pythonDownload')}
          </button>
        ) : null}
        <span className="text-muted-foreground ms-auto text-[11px]">{t('ai.pythonHint')}</span>
        <button
          type="button"
          className={primaryButton}
          onClick={() => setDraft({ id: '', name: '', description: '', code: '# Reads CIXI_INPUT JSONL, writes CIXI_OUTPUT JSONL.\n' })}
        >
          {t('ai.pythonNew')}
        </button>
      </div>
      {scripts.length ? (
        <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
          {scripts.map((script) => (
            <article key={script.id} className="border-border flex flex-col gap-1 rounded-sm border p-2">
              <div className="flex items-center gap-2">
                <strong className="min-w-0 flex-1 truncate text-[12px]">{script.name}</strong>
                <span className="border-border text-muted-foreground rounded-sm border px-1 text-[10px]">
                  {script.builtin ? t('ai.builtin') : `v${script.version ?? 1}`}
                </span>
              </div>
              <p className="text-muted-foreground line-clamp-2 text-[11px]">{script.description || ''}</p>
              <span className="text-muted-foreground font-mono text-[10px]">{script.id}</span>
              <div className="mt-auto flex gap-1 pt-1">
                <button
                  type="button"
                  className={smallButton}
                  disabled={busy}
                  onClick={() => void edit(script.id)}
                >
                  {t(script.builtin ? 'ai.fork' : 'ai.edit')}
                </button>
                {!script.builtin ? (
                  <button
                    type="button"
                    className="text-destructive border-destructive/40 hover:bg-destructive/5 rounded-sm border px-2 py-1 text-[11px]"
                    disabled={busy}
                    onClick={() => void remove(script.id)}
                  >
                    {t('ai.delete')}
                  </button>
                ) : null}
              </div>
            </article>
          ))}
        </div>
      ) : (
        <p className="text-muted-foreground text-[11px]">{t('ai.pythonEmpty')}</p>
      )}
      {draft ? (
        <section className="border-border bg-background flex flex-col gap-2 rounded-sm border p-3">
          <h3 className="text-[12px] font-medium">
            {draft.id || t('ai.pythonNew')}
            {draft.builtin ? ` · ${t('ai.fork')}` : ''}
          </h3>
          <label className={label}>
            <span>{t('ai.fieldId')}</span>
            <input
              className={input}
              value={draft.id}
              disabled={draft.builtin}
              onChange={(event) => setDraft({ ...draft, id: event.target.value })}
            />
          </label>
          <label className={label}>
            <span>{t('ai.skillName')}</span>
            <input
              className={input}
              value={draft.name}
              onChange={(event) => setDraft({ ...draft, name: event.target.value })}
            />
          </label>
          <label className={label}>
            <span>{t('ai.skillDescription')}</span>
            <input
              className={input}
              value={draft.description || ''}
              onChange={(event) => setDraft({ ...draft, description: event.target.value })}
            />
          </label>
          <label className={label}>
            <span>{t('ai.fieldCode')}</span>
            <textarea
              className={input + ' font-mono leading-5'}
              rows={12}
              value={draft.code || ''}
              onChange={(event) => setDraft({ ...draft, code: event.target.value })}
            />
          </label>
          <div className="flex gap-2">
            {draft.builtin ? (
              <button type="button" className={primaryButton} disabled={busy} onClick={() => void fork(draft.id)}>
                {t('ai.fork')}
              </button>
            ) : (
              <button type="button" className={primaryButton} disabled={busy} onClick={() => void save()}>
                {t('ai.save')}
              </button>
            )}
            <button type="button" className={smallButton} onClick={() => setDraft(null)}>
              {t('ai.close')}
            </button>
          </div>
        </section>
      ) : null}
      <section className="border-border bg-background flex flex-col gap-2 rounded-sm border p-3">
        <h3 className="text-[12px] font-medium">{t('ai.pythonTry')}</h3>
        <label className={label}>
          <span>{t('ai.pythonScript')}</span>
          <select className={input} value={runId} onChange={(event) => setRunId(event.target.value)}>
            {scripts.map((script) => (
              <option key={script.id} value={script.id}>
                {script.name}
              </option>
            ))}
          </select>
        </label>
        <label className={label}>
          <span>{t('ai.rowsJson')}</span>
          <textarea className={input + ' font-mono'} rows={2} value={rowsJson} onChange={(event) => setRowsJson(event.target.value)} />
        </label>
        <label className={label}>
          <span>{t('ai.argsJson')}</span>
          <textarea className={input + ' font-mono'} rows={2} value={argsJson} onChange={(event) => setArgsJson(event.target.value)} />
        </label>
        <div className="flex items-center gap-2">
          <button type="button" className={primaryButton} onClick={() => void run()}>
            {t('ai.pythonRun')}
          </button>
          <span className="text-muted-foreground min-w-0 flex-1 truncate text-[11px]">{statusLine}</span>
        </div>
        {output ? (
          <pre className="border-border bg-background max-h-48 overflow-auto rounded-sm border p-2 font-mono text-[10px] whitespace-pre-wrap">
            {output}
          </pre>
        ) : null}
      </section>
    </div>
  )
}
