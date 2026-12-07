/* The product's tool cards. The library owns the tool-call part and the approval gate; these
 * components only draw what this product's tools mean. */
import { useState } from 'react'
import type { ToolApprovalResponse, ToolCallMessagePartComponent } from '@assistant-ui/react'
import { CheckIcon, CopyIcon } from 'lucide-react'

import { AgentPlan } from '@/components/assistant-ui/elements/agent-plan'
import { ApprovalCard } from '@/components/assistant-ui/elements/approval-card'
import { ArtifactCard } from '@/components/assistant-ui/elements/artifact-card'
import { ThinkingIndicator } from '@/components/assistant-ui/elements/thinking-indicator'
import { ArtifactPreview } from './ArtifactPreview'
import { UiBlockView, type UiBlockNode } from '@/components/UiBlock'
import { applyArtifact, lastApplySeq, undoArtifact } from './host'
import { post, productUrl } from './api'
import { approvalDecision, type Artifact } from './model'
import { armMonitor, type MonitorSpec } from './Monitors'
import { useSession } from './session-context'
import { callPanel } from './shell/actions'
import { usePanelStore } from './shell/store'
import { activityLabel, artifactActivity } from './activity'
import { has, t } from '@/i18n'

type Answers = Record<string, { optionIds?: string[]; text?: string }>

export const QuestionToolUI: ToolCallMessagePartComponent = ({ args, result, approval, respondToApproval }) => {
  const questions = (approval?.questions ??
    (args as { questions?: { id: string; header?: string; question: string; options?: unknown[] }[] })?.questions ??
    []) as {
    id: string
    header?: string
    prompt?: string
    question?: string
    options?: { id: string; label: string; description?: string }[]
    multiple?: boolean
    allowFreeform?: boolean
  }[]
  const [answers, setAnswers] = useState<Answers>({})
  const [busy, setBusy] = useState(false)

  if (result !== undefined && !approval) {
    // A reloaded card carries the tool's answer as its stored text; a live card already has the
    // answer payload. Both must name the same choice, or the reader's pick vanishes on refresh.
    let parsed: unknown = result
    if (typeof result === 'string') {
      try {
        parsed = JSON.parse(result)
      } catch {
        parsed = result
      }
    }
    const values = Array.isArray(parsed) ? parsed : Object.values((parsed as Record<string, unknown>) || {})
    const rows = values.flatMap((value) => (Array.isArray(value) ? value : [value])) as {
      selected?: string[]
      custom?: string
    }[]
    const chosen = rows
      .flatMap((row) => [...(row?.selected || []), ...(row?.custom ? [String(row.custom)] : [])])
      .filter(Boolean)
    // The answered card reads like the question it was: the prompt on top, the reader's choice
    // below. It used to print “已回答” twice, the upper line carrying no question at all.
    const prompts = questions.map((question) => ({
      header: question.header,
      text: question.prompt ?? question.question ?? '',
    }))
    return (
      <div className="border-border bg-card aui-enter overflow-hidden rounded-lg border">
        {prompts.map((prompt, index) => (
          <div key={index} className="px-3 py-2">
            {prompt.header ? <div className="text-muted-foreground text-[11px]">{prompt.header}</div> : null}
            <div className="text-[13px] leading-5">{prompt.text}</div>
          </div>
        ))}
        <div className="border-border text-muted-foreground border-t px-3 py-2 text-xs">
          {t('ai.questionAnswered')}
          {chosen.length ? `: ${chosen.join('、')}` : ''}
        </div>
      </div>
    )
  }

  const ready = questions.every((question) => {
    const answer = answers[question.id]
    return Boolean(answer && ((answer.optionIds || []).length || answer.text))
  })

  const submit = async () => {
    if (!ready || busy || !respondToApproval) return
    setBusy(true)
    try {
      await respondToApproval({ answers } as unknown as ToolApprovalResponse)
    } finally {
      setBusy(false)
    }
  }

  if (!approval) {
    // The call exists before the engine pauses on it: the card is still being made, and an
    // interactive one with no approval to send would answer nothing.
    return (
      <div
        data-slot="question-card"
        className="border-border bg-card aui-enter flex w-full max-w-md flex-col gap-2 rounded-lg border p-3"
      >
        <ThinkingIndicator label={t('ai.activity.questionCard')} className="text-[12px]" />
      </div>
    )
  }

  return (
    <div data-slot="question-card" className="border-border bg-card aui-enter flex w-full max-w-md flex-col gap-3 rounded-lg border p-3">
      {questions.map((question) => {
        const answer = answers[question.id] || {}
        const chosen = new Set(answer.optionIds || [])
        const prompt = question.prompt ?? question.question ?? ''
        return (
          <div key={question.id} className="flex flex-col gap-2">
            {question.header ? <div className="text-muted-foreground text-xs">{question.header}</div> : null}
            <div className="text-[13px] leading-5">{prompt}</div>
            <div className="aui-stagger flex flex-col gap-1">
              {(question.options || []).map((option) => (
                <button
                  key={option.id}
                  type="button"
                  className={
                    'aui-press rounded-md border px-2.5 py-1.5 text-start text-[13px] transition-[background-color,border-color,box-shadow,transform] duration-150 ' +
                    (chosen.has(option.id)
                      ? 'border-foreground/40 bg-foreground/[0.06] shadow-[inset_2px_0_0_var(--ink)]'
                      : 'border-border hover:bg-foreground/[0.04]')
                  }
                  onClick={() => {
                    setAnswers((previous) => {
                      const current = previous[question.id] || {}
                      const next = new Set(current.optionIds || [])
                      if (question.multiple) {
                        if (next.has(option.id)) next.delete(option.id)
                        else next.add(option.id)
                      } else {
                        next.clear()
                        next.add(option.id)
                      }
                      return { ...previous, [question.id]: { ...current, optionIds: [...next] } }
                    })
                  }}
                >
                  {option.label}
                  {option.description ? (
                    <span className="text-muted-foreground block text-xs">{option.description}</span>
                  ) : null}
                </button>
              ))}
            </div>
            {question.allowFreeform !== false ? (
              <textarea
                className="border-border bg-background min-h-8 w-full resize-none rounded-md border px-2 py-1.5 text-[13px] outline-none"
                rows={2}
                placeholder={t('ai.customAnswerRefs')}
                value={answer.text || ''}
                onChange={(event) =>
                  setAnswers((previous) => ({
                    ...previous,
                    [question.id]: { ...(previous[question.id] || {}), text: event.target.value },
                  }))
                }
              />
            ) : null}
          </div>
        )
      })}
      <button
        type="button"
        className="border-foreground bg-transparent text-foreground hover:bg-foreground/[0.06] aui-press self-end rounded-md border px-3 py-1 text-[12px] disabled:opacity-40"
        disabled={!ready || busy}
        onClick={() => void submit()}
      >
        {t('ai.answer')}
      </button>
    </div>
  )
}

export const ApprovalToolUI: ToolCallMessagePartComponent = ({ args, approval, result, respondToApproval }) => {
  const session = useSession()
  const [busy, setBusy] = useState(false)
  const prompt = String(approval?.prompt || (args as { summary?: string })?.summary || '')
  const detail = (args as { detail?: Record<string, unknown> })?.detail || {}
  // A batched interrupt registers one pending call carrying every action; the card's own plan says
  // "allow once" for all of them, so list the rest instead of hiding what else is being approved.
  const extras = (session.pending.find((row) => row.callId === approval?.id)?.questions || []).slice(1)
  const facts = [
    ...Object.entries(detail).map(([label, value]) => ({
      label,
      value: typeof value === 'string' ? value : JSON.stringify(value),
    })),
    ...extras.map((question) => ({
      label: String(question.header || t('ai.approvalBatch')),
      value: String(question.question || ''),
    })),
  ]
  const decision = approvalDecision(result)
  const batch = extras.length > 0
  const state =
    approval?.approved === false || decision === false
      ? 'denied'
      : result !== undefined
        ? 'done'
        : 'request'
  const respond = async (approved: boolean) => {
    if (busy) return
    setBusy(true)
    try {
      await respondToApproval({ approved } as unknown as ToolApprovalResponse)
    } finally {
      setBusy(false)
    }
  }
  return (
    <ApprovalCard
      state={state}
      title={t(state === 'denied' ? 'ai.approvalDeniedTitle' : state === 'done' ? 'ai.approvalDoneTitle' : 'ai.toolRunningApproval')}
      subtitle={String((args as { summary?: string })?.summary || '')}
      description={prompt}
      details={facts}
      allowOnceLabel={t(batch ? 'ai.approvalAllowAll' : 'ai.approvalAllow')}
      denyLabel={t(batch ? 'ai.approvalDenyAll' : 'ai.approvalDeny')}
      onAllowOnce={() => void respond(true)}
      onDeny={() => void respond(false)}
    />
  )
}

export const PlanToolUI: ToolCallMessagePartComponent = ({ args, result }) => {
  const session = useSession()
  const openPanel = usePanelStore((state) => state.open)
  const [bridge, setBridge] = useState('')
  const steps = ((result as { steps?: { title?: string; status?: string }[] })?.steps ||
    (args as { steps?: { title?: string; status?: string }[] })?.steps ||
    []) as {
    title?: string
    status?: string
  }[]
  if (!steps.length) return null
  const active = steps.findIndex((step) => step.status === 'in_progress' || step.status === 'running')
  /* A plan step becomes a TODO only when the user clicks it: the plan is the model's, the todo list
     is the person's, and the two live in different stores on purpose. */
  const toTodo = async (index: number) => {
    const title = String(steps[index].title || '').trim()
    if (!title) return
    try {
      await callPanel('todos', 'todo.add', {
        title,
        origin: 'plan',
        conversation_id: session.activeId || '',
      })
      setBridge(t('ai.planToTodoDone'))
      openPanel('todos')
    } catch (failure) {
      setBridge((failure as Error).message)
    }
  }
  return (
    <div className="flex flex-col gap-1">
      <AgentPlan
        title={t('ai.plan')}
        steps={steps.map((step) => ({ label: String(step.title || '') }))}
        activeIndex={active < 0 ? steps.filter((step) => step.status === 'done' || step.status === 'completed').length : active}
        stepAction={{ label: t('ai.planToTodo'), onSelect: (index) => void toTodo(index) }}
      />
      {bridge ? <p className="text-muted-foreground text-[11px]">{bridge}</p> : null}
    </div>
  )
}

function parseArtifact(part: { args?: unknown; result?: unknown }): Artifact {
  const fromResult = (part.result as { artifact?: Artifact })?.artifact
  if (fromResult) return fromResult
  const args = part.args as {
    artifact?: Artifact
    kind?: string
    payload?: Record<string, unknown>
    summary?: string
  }
  if (args?.artifact) return args.artifact
  // The model calls present_artifact(kind, payload, summary); the live `artifact` event is the
  // other shape. Both must render the same card.
  if (args?.kind) return { kind: args.kind, payload: args.payload || {}, summary: args.summary || '' }
  return {}
}

export const ArtifactToolUI: ToolCallMessagePartComponent = ({ args, result }) => {
  const session = useSession()
  const openPanel = usePanelStore((state) => state.open)
  const artifact = parseArtifact({ args, result })
  const [copied, setCopied] = useState(false)
  const [status, setStatus] = useState('')
  const [appliedSeq, setAppliedSeq] = useState(0)
  const [preview, setPreview] = useState('')
  const [busy, setBusy] = useState(false)
  const kind = String(artifact.kind || '')
  const payload = artifact.payload || {}
  const running = result === undefined
  const title = String(
    (payload as { title?: string; name?: string; text?: string }).title ||
      (payload as { name?: string }).name ||
      (kind === 'memory' ? (payload as { text?: string }).text : '') ||
      artifact.summary ||
      kind ||
      'artifact',
  )
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(JSON.stringify(payload, null, 2))
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }
  const apply = async (run = false) => {
    if (busy) return
    setStatus('')
    setBusy(true)
    try {
      const message = await applyArtifact(
        artifact,
        {
          openPanel,
          implement: (text) => session.send(text, [], undefined, { references: [], quote: '', fromComposer: false }),
        },
        { run, preview },
      )
      setStatus(message)
      // The token names THIS apply; only while it is still the canvas's last one does undo appear,
      // so a second card's apply cannot be taken back by the first card's button.
      if (message && (kind === 'workflow' || kind === 'workflow_draft')) setAppliedSeq(lastApplySeq())
      // The page owns the writer, so it also owns telling the server the proposal was used; without
      // this the artifacts panel showed every applied card as merely proposed.
      if (message && artifact.id) {
        void post(`/artifacts/${encodeURIComponent(String(artifact.id))}/applied`).catch(() => undefined)
      }
    } catch (failure) {
      setStatus((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }
  const undo = () => {
    if (busy) return
    try {
      setStatus(undoArtifact(appliedSeq))
      setAppliedSeq(0)
    } catch (failure) {
      setStatus((failure as Error).message)
    }
  }
  const applyMonitor = async (auto: boolean) => {
    if (busy) return
    setStatus('')
    setBusy(true)
    try {
      const raw = (payload as { spec?: MonitorSpec }).spec
      const spec = (raw && typeof raw === 'object' ? raw : payload) as MonitorSpec
      await armMonitor(session, spec, auto)
      setStatus(t('ai.monitor.armed'))
    } catch (failure) {
      setStatus((failure as Error).message)
    } finally {
      setBusy(false)
    }
  }
  if (kind === 'ui_block') {
    /* A block is drawn, not applied: no Apply button, no artifact row to write. The copy action
       stays so the reader can take the JSON elsewhere. */
    const block = (payload as { block?: UiBlockNode }).block || { type: '' }
    return (
      <div data-slot="ui-block-artifact" className="aui-enter-soft my-2 flex w-full max-w-xl flex-col gap-2">
        <UiBlockView block={block} />
        <div className="flex items-center gap-2">
          <button
            type="button"
            className="border-border text-muted-foreground hover:text-foreground inline-flex items-center gap-1 rounded-md border px-2 py-1 text-xs"
            onClick={() => void copy()}
          >
            {copied ? <CheckIcon className="size-3" /> : <CopyIcon className="size-3" />}
            {t(copied ? 'ai.copied' : 'ai.copy')}
          </button>
          <span className="text-muted-foreground text-[11px]">{t('ai.uiBlock.readOnly')}</span>
        </div>
      </div>
    )
  }
  return (
    <div className="aui-enter-soft my-2 flex w-full max-w-sm flex-col gap-2">
      <ArtifactCard
        title={title}
        meta={has(`ai.artifactKind.${kind}`) ? t(`ai.artifactKind.${kind}`) : has(`ai.ref.${kind}`) ? t(`ai.ref.${kind}`) : kind}
      />
      <ArtifactPreview kind={kind} payload={payload} onPreview={setPreview} />
      {running ? (
        <ThinkingIndicator label={activityLabel(artifactActivity(kind))} className="text-[11px]" />
      ) : null}
      {/* One line: each action keeps its own words, and the row spends the rest on the status. */}
      <div className="aui-stagger flex items-center gap-2 overflow-hidden [&>button]:shrink-0 [&>button]:whitespace-nowrap">
        <button
          type="button"
          className="border-border text-muted-foreground hover:text-foreground inline-flex items-center gap-1 rounded-md border px-2 py-1 text-xs"
          onClick={() => void copy()}
        >
          {copied ? <CheckIcon className="size-3" /> : <CopyIcon className="size-3" />}
          {t(copied ? 'ai.copied' : 'ai.copy')}
        </button>
        {kind === 'monitor' ? (
          <>
            <button
              type="button"
              className="border-foreground bg-transparent text-foreground hover:bg-foreground/[0.06] rounded-md border px-2 py-1 text-xs"
              onClick={() => void applyMonitor(true)}
            >
              {t('ai.monitor.autoShort')}
            </button>
            <button
              type="button"
              className="border-border text-muted-foreground hover:text-foreground rounded-md border px-2 py-1 text-xs"
              onClick={() => void applyMonitor(false)}
            >
              {t('ai.monitor.notifyShort')}
            </button>
          </>
        ) : kind === 'workflow' || kind === 'workflow_draft' ? (
          <>
            <button
              type="button"
              className="border-foreground bg-transparent text-foreground hover:bg-foreground/[0.06] rounded-md border px-2 py-1 text-xs"
              onClick={() => void apply()}
            >
              {t('ai.workflowLoad')}
            </button>
            <button
              type="button"
              className="border-border text-muted-foreground hover:text-foreground rounded-md border px-2 py-1 text-xs"
              onClick={() => void apply(true)}
            >
              {t('ai.workflowLoadRun')}
            </button>
          </>
        ) : kind === 'chart_spec' ? (
          <button
            type="button"
            className="border-foreground bg-transparent text-foreground hover:bg-foreground/[0.06] rounded-md border px-2 py-1 text-xs"
            onClick={() => void apply()}
          >
            {t('ai.chartRender')}
          </button>
        ) : kind === 'memory' ? (
          <button
            type="button"
            className="border-foreground bg-transparent text-foreground hover:bg-foreground/[0.06] rounded-md border px-2 py-1 text-xs"
            onClick={() => void apply()}
          >
            {t('ai.remember')}
          </button>
        ) : kind === 'skill_draft' ? (
          <button
            type="button"
            className="border-foreground bg-transparent text-foreground hover:bg-foreground/[0.06] rounded-md border px-2 py-1 text-xs"
            onClick={() => void apply()}
          >
            {t('ai.openEditor')}
          </button>
        ) : kind === 'plugin_manifest' || kind === 'plugin' ? (
          <button
            type="button"
            className="border-foreground bg-transparent text-foreground hover:bg-foreground/[0.06] rounded-md border px-2 py-1 text-xs"
            onClick={() => void apply()}
          >
            {t('ai.openInstaller')}
          </button>
        ) : kind === 'file' ? (
          <button
            type="button"
            className="border-foreground bg-transparent text-foreground hover:bg-foreground/[0.06] rounded-md border px-2 py-1 text-xs"
            onClick={() => void apply()}
          >
            {t('ai.openViewer')}
          </button>
        ) : (
          <button
            type="button"
            className="border-foreground bg-transparent text-foreground hover:bg-foreground/[0.06] rounded-md border px-2 py-1 text-xs"
            onClick={() => void apply()}
          >
            {t('ai.artifactImplement')}
          </button>
        )}
        <span className="text-muted-foreground truncate text-xs">{busy ? t('ai.activity.applying') : status}</span>
        {appliedSeq !== 0 && appliedSeq === lastApplySeq() ? (
          <button
            type="button"
            className="text-muted-foreground hover:text-foreground shrink-0 border-0 bg-transparent text-xs underline-offset-2 hover:underline"
            onClick={undo}
          >
            {t('ai.undoApply')}
          </button>
        ) : null}
      </div>
    </div>
  )
}

/** The engine's general-purpose subagent (`task`): one readable card instead of a generic tool row. */
export const SubagentToolUI: ToolCallMessagePartComponent = ({ args, result, status }) => {
  const description = String((args as { description?: string })?.description || '')
  const running = status?.type === 'running'
  const text =
    typeof result === 'string'
      ? result
      : result === undefined || result === null
        ? ''
        : JSON.stringify(result, null, 2)
  return (
    <div
      data-slot="subagent-card"
      className="aui-enter border-border bg-card my-2 flex w-full max-w-sm flex-col gap-2 rounded-lg border p-3"
    >
      <div className="flex min-w-0 items-baseline gap-2">
        <span className="text-muted-foreground shrink-0 font-mono text-[10px] uppercase tracking-wide">
          {t('ai.subagent')}
        </span>
        <span className="min-w-0 flex-1 truncate text-[12.5px]">{description || 'task'}</span>
        <span className="text-muted-foreground shrink-0 text-[10px]">
          {running ? t('ai.subagentWorking') : t('ai.subagentDone')}
        </span>
      </div>
      {text ? (
        <pre className="bg-muted/40 text-foreground/90 max-h-40 overflow-auto rounded-md p-2 font-mono text-[11px] leading-relaxed break-words whitespace-pre-wrap">
          {text.slice(0, 1200)}
        </pre>
      ) : null}
    </div>
  )
}

/** The real browser: a screenshot the user can open, plus the one line saying what was read. */
export const BrowserToolUI: ToolCallMessagePartComponent = ({ result, status }) => {
  let data: Record<string, unknown> = {}
  if (typeof result === 'string') {
    try {
      const parsed = JSON.parse(result) as unknown
      data = parsed && typeof parsed === 'object' ? (parsed as Record<string, unknown>) : {}
    } catch {
      data = {}
    }
  } else if (result && typeof result === 'object') {
    data = result as Record<string, unknown>
  }
  const shot = (data.shot || {}) as { id?: string; url?: string }
  const page = ((data.page as Record<string, unknown>) || data) as { url?: string; title?: string }
  const src = String(
    shot.url ? productUrl(String(shot.url)) : shot.id ? productUrl(`/api/ai/ws/browser/shots/${shot.id}`) : '',
  )
  const verdict = String(data.verdict || '')
  const line = String(page.title || page.url || '')
  if (!src && !line) {
    // A refusal arrives as its own text and has no shot; the running state is the only thing worth
    // drawing, so a finished refusal stays out of the way instead of becoming an empty card.
    if (status?.type !== 'running') return null
    return (
      <div className="border-border bg-card aui-enter my-2 flex w-full max-w-sm items-center rounded-lg border px-3 py-2">
        <span className="text-muted-foreground text-xs">{t('ai.browserReading')}</span>
      </div>
    )
  }
  const verdictKey = `ai.browserVerdict.${verdict}`
  return (
    <div
      data-slot="browser-card"
      className="aui-enter border-border bg-card my-2 flex w-full max-w-md flex-col overflow-hidden rounded-lg border"
    >
      {src ? (
        <a href={page.url || src} target="_blank" rel="noreferrer" className="bg-muted/30 block">
          <img
            src={src}
            alt={t('ai.browserShotAlt', { title: line })}
            className="max-h-72 w-full object-cover object-top"
          />
        </a>
      ) : null}
      <div className="flex min-w-0 items-baseline gap-2 px-3 py-2">
        <span className="text-muted-foreground min-w-0 flex-1 truncate text-[12.5px]">{line}</span>
        {verdict && verdict !== 'ok' && has(verdictKey) ? (
          <span className="text-foreground shrink-0 text-[11px]">{t(verdictKey)}</span>
        ) : null}
      </div>
    </div>
  )
}

/** Fallback for every tool this product has no dedicated card for: the library's ToolFallback. */
