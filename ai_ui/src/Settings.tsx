/* Provider settings and the spend block.
 *
 * The form is the classic panel's: provider, model, key, local-only, capabilities, scope, test.
 * Everything a provider claims (capabilities, notes, models, balance) is the server's answer; the
 * key stays in this browser and travels only inside a request body.
 */
import { useCallback, useEffect, useState } from 'react'
import { Loader2Icon, XIcon } from 'lucide-react'

import { json, post } from './api'
import { has, t } from './i18n'
import { loadPrefs, modelFor } from './prefs'
import type { Session } from './useAiSession'

type Balance = {
  supported?: boolean
  available?: boolean
  currency?: string
  balances?: { currency?: string; total?: number }[]
}

type Meter = { percent?: number; status?: string; resetsAt?: string }

type ProviderUsage = { supported?: boolean; usage?: Record<string, Meter> }

type ConversationUsage = {
  calls?: number
  total_tokens?: number
  prompt_tokens?: number
  completion_tokens?: number
  cache_hit_rate?: number
  cost?: number | null
  currency?: string
  models?: { provider?: string; model?: string }[]
}

function providerName(session: Session, id: string): string {
  const row = session.bootstrap?.providers?.find((item) => item.id === id)
  if (row?.label) return row.label
  const key = row?.label_key || `ai.provider.${id}`
  return has(key) ? t(key) : id
}

function money(amount: number | null | undefined, currency?: string, digits?: number): string {
  if (amount === null || amount === undefined) return '—'
  const code = String(currency || '').toUpperCase()
  const symbol = code === 'CNY' ? '¥' : code === 'USD' ? '$' : ''
  const places = Number.isFinite(digits) ? Number(digits) : Number(amount) < 0.01 ? 6 : 4
  return symbol + Number(amount).toFixed(places)
}

export function SettingsPanel({
  session,
  onClose,
  inline = false,
}: {
  session: Session
  onClose: () => void
  inline?: boolean
}) {
  const providers = session.bootstrap?.providers || []
  const provider = session.config.provider
  const runtime = session.config.runtime
  const runtimeRow = (session.bootstrap?.runtimes || []).find((item) => item.id === runtime)
  const runtimeLabel = runtime
    ? runtimeRow?.label_key && has(runtimeRow.label_key)
      ? t(runtimeRow.label_key)
      : has(`ai.runtime.${runtime}`)
        ? t(`ai.runtime.${runtime}`)
        : runtime
    : ''
  const row = providers.find((item) => item.id === provider)
  const models = row?.models || []
  const capabilities = row?.capabilities || []
  const [keys, setKeys] = useState<Record<string, string>>(() => loadPrefs().keys)
  const [scope, setScope] = useState(String(session.bootstrap?.settings?.ai_context_scope || 'summary'))
  const [test, setTest] = useState('')
  const [testing, setTesting] = useState(false)
  const [status, setStatus] = useState('')
  const [localOnly, setLocalOnly] = useState(session.config.localOnly)

  const save = () => {
    for (const [id, value] of Object.entries(keys)) session.saveProviderKey(id, value)
    // The switch is local state until Save: Cancel really cancels it, like every other field here.
    session.updateConfig({ localOnly })
    void post('/settings', { key: 'ai_context_scope', value: scope }).catch(() => undefined)
    onClose()
  }

  const runTest = async () => {
    if (runtime || !provider) {
      setTest(t('ai.runtimeTestUnavailable'))
      return
    }
    const model = session.config.model || models[0]?.id || ''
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

  const refreshModels = async () => {
    setStatus('')
    const loaded = await session.loadModels(provider)
    // `loadModels` keeps its failure to itself (a silent daemon must not raise a banner at boot),
    // so the button reports what the click actually achieved instead of claiming success.
    setStatus(t(loaded ? 'ai.refreshModelsBtn' : 'ai.refreshModelsFailed'))
  }

  const body = (
      <div className="border-border bg-card aui-enter flex max-h-[88vh] w-full max-w-[460px] flex-col gap-3 overflow-y-auto rounded-lg border p-4 shadow-(--shadow)">
        <div className="flex items-center justify-between">
          <div>
            <div className="text-sm font-medium">{t('ai.settingsTitle')}</div>
            <p className="text-muted-foreground text-[11px]">{t('ai.settingsHint')}</p>
          </div>
          <button type="button" className="hover:bg-foreground/[0.06] rounded-sm p-1" onClick={onClose}>
            <XIcon className="size-4" />
          </button>
        </div>
        {runtime ? (
          <p className="text-muted-foreground border-border rounded-sm border px-2 py-1.5 text-[11px]">
            {t('ai.runtimeCurrent', { name: runtimeLabel })}
          </p>
        ) : null}
        <div className="grid grid-cols-2 gap-2">
          <label className="flex flex-col gap-1 text-xs">
            <span className="text-muted-foreground">{t('ai.provider')}</span>
            <select
              className="border-border bg-background rounded-sm border px-2 py-1.5 text-[13px]"
              value={provider}
              onChange={(event) => {
                const next = event.target.value
                const prefs = loadPrefs()
                session.updateConfig({
                  provider: next,
                  model: modelFor(providers.find((item) => item.id === next)?.models, prefs.models[next] || ''),
                })
                if (providers.find((item) => item.id === next)?.local_only) void session.loadModels(next)
              }}
            >
              {runtime ? (
                <option value="" disabled>
                  {t('ai.runtimeCurrent', { name: runtimeLabel })}
                </option>
              ) : null}
              {providers.map((item) => (
                <option key={item.id} value={item.id}>
                  {providerName(session, item.id)}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-xs">
            <span className="text-muted-foreground">{t('ai.model')}</span>
            <select
              className="border-border bg-background rounded-sm border px-2 py-1.5 text-[13px]"
              value={session.config.model}
              disabled={Boolean(runtime)}
              onChange={(event) => session.updateConfig({ model: event.target.value })}
            >
              {!models.some((item) => item.id === session.config.model) && session.config.model ? (
                <option value={session.config.model}>{session.config.model}</option>
              ) : null}
              {models.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.label || item.id}
                </option>
              ))}
            </select>
          </label>
        </div>
        <label className="flex flex-col gap-1 text-xs">
          <span className="text-muted-foreground">{t('ai.key')}</span>
          <input
            type="password"
            autoComplete="off"
            className="border-border bg-background rounded-sm border px-2 py-1.5 font-mono text-[12px]"
            value={keys[provider] || ''}
            disabled={Boolean(runtime)}
            placeholder={t('ai.keyPlaceholder')}
            onChange={(event) => setKeys((previous) => ({ ...previous, [provider]: event.target.value }))}
          />
        </label>
        <label className="flex items-start gap-2 text-xs">
          <input
            type="checkbox"
            className="mt-0.5"
            checked={localOnly}
            onChange={(event) => setLocalOnly(event.target.checked)}
          />
          <span>{t('ai.localOnly')}</span>
        </label>
        <p className="text-muted-foreground text-[11px]">{t('ai.localOnlyHint')}</p>
        {capabilities.length ? (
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
        ) : null}
        {row?.notes ? (
          <p className="text-muted-foreground text-[11px]">{row.notes}</p>
        ) : row?.notes_key && has(row.notes_key) ? (
          <p className="text-muted-foreground text-[11px]">{t(row.notes_key)}</p>
        ) : null}
        <label className="flex flex-col gap-1 text-xs">
          <span className="text-muted-foreground">{t('ai.contextScope')}</span>
          <select
            className="border-border bg-background rounded-sm border px-2 py-1.5 text-[13px]"
            value={scope}
            onChange={(event) => setScope(event.target.value)}
          >
            <option value="off">{t('ai.contextOff')}</option>
            <option value="summary">{t('ai.contextSummary')}</option>
            <option value="full">{t('ai.contextFull')}</option>
          </select>
        </label>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            className="border-border text-muted-foreground hover:text-foreground rounded-sm border px-2 py-1 text-xs disabled:opacity-40"
            disabled={testing || Boolean(runtime) || !provider}
            onClick={() => void runTest()}
          >
            {testing ? <Loader2Icon className="size-3 animate-spin" /> : t('ai.test')}
          </button>
          <button
            type="button"
            className="border-border text-muted-foreground hover:text-foreground rounded-sm border px-2 py-1 text-xs disabled:opacity-40"
            disabled={Boolean(runtime) || !provider}
            onClick={() => void refreshModels()}
          >
            {t('ai.refreshModelsBtn')}
          </button>
          <span className="text-muted-foreground min-w-0 flex-1 truncate text-xs">{test || status}</span>
        </div>
        <SpendBlock session={session} />
        <div className="flex justify-end gap-2">
          <button
            type="button"
            className="border-border text-muted-foreground rounded-sm border px-3 py-1 text-xs"
            onClick={onClose}
          >
            {t('dialog.cancel')}
          </button>
          <button
            type="button"
            className="border-foreground text-foreground hover:bg-foreground/[0.06] rounded-sm border px-3 py-1 text-xs"
            onClick={save}
          >
            {t('ai.save')}
          </button>
        </div>
      </div>
  )
  if (inline) {
    return (
      <div data-slot="settings-panel" className="flex h-full justify-center overflow-y-auto p-3">
        {body}
      </div>
    )
  }
  return (
    <div
      data-slot="settings-panel"
      role="dialog"
      aria-modal="true"
      className="aui-fade-in fixed inset-0 z-50 flex items-center justify-center bg-(--scrim)"
    >
      {body}
    </div>
  )
}

/* The provider's own balance and meters plus this conversation's tokens. Every number is the
 * server's (or the gateway's); a kind it does not publish is named, never drawn as zero. */
function SpendBlock({ session }: { session: Session }) {
  const [balance, setBalance] = useState<Balance | null>(null)
  const [usage, setUsage] = useState<ProviderUsage | null>(null)
  const [conversation, setConversation] = useState<ConversationUsage | null>(null)
  const [loading, setLoading] = useState(false)

  const provider = session.config.provider
  const key = loadPrefs().keys[provider] || ''

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const [balanceAnswer, usageAnswer, conversationAnswer] = await Promise.all([
        key
          ? json<Balance>(`/providers/${encodeURIComponent(provider)}/balance`, {
              headers: { 'X-Provider-Key': key },
            }).catch(() => null)
          : Promise.resolve(null),
        key
          ? json<ProviderUsage>(`/providers/${encodeURIComponent(provider)}/usage`, {
              headers: { 'X-Provider-Key': key },
            }).catch(() => null)
          : Promise.resolve(null),
        session.activeId
          ? json<{ usage?: ConversationUsage }>(`/usage?conversation_id=${encodeURIComponent(session.activeId)}`).catch(
              () => null,
            )
          : Promise.resolve(null),
      ])
      setBalance(balanceAnswer)
      setUsage(usageAnswer && usageAnswer.supported ? usageAnswer : null)
      setConversation(conversationAnswer?.usage || null)
    } finally {
      setLoading(false)
    }
  }, [key, provider, session.activeId])

  useEffect(() => {
    void load()
  }, [load])

  const meters = usage?.usage || {}
  const models = (conversation?.models || [])
    .map((item) => (item.provider ? `${item.provider} / ` : '') + item.model)
    .filter(Boolean)
  const rows: { label: string; value: string }[] = []
  if (balance?.supported) {
    for (const item of balance.balances || []) {
      const label = item.currency || balance.currency || ''
      rows.push({ label: `${t('ai.spend.balance')} · ${label}`, value: money(item.total, item.currency || label, 2) })
    }
    if (!(balance.balances || []).length) rows.push({ label: t('ai.spend.noBalance'), value: '—' })
  } else if (balance?.supported === false) {
    rows.push({ label: t('ai.spend.unsupported'), value: '' })
  }
  if (models.length) rows.push({ label: t('ai.spend.models'), value: models.join('、') })
  if (conversation && (conversation.total_tokens || conversation.calls)) {
    rows.push({ label: t('ai.spend.input'), value: String(conversation.prompt_tokens ?? 0) })
    rows.push({ label: t('ai.spend.output'), value: String(conversation.completion_tokens ?? 0) })
    rows.push({
      label: t('ai.spend.cacheRate'),
      value: `${Math.round((conversation.cache_hit_rate || 0) * 1000) / 10}%`,
    })
    if (conversation.cost !== null && conversation.cost !== undefined) {
      rows.push({
        label: `${t('ai.spend.cost')} ${t('ai.spend.estimated')}`,
        value: money(conversation.cost, conversation.currency),
      })
    }
  } else if (session.activeId) {
    rows.push({ label: t('ai.spend.empty'), value: '' })
  }

  return (
    <section data-slot="settings-spend" className="border-border flex flex-col gap-1.5 rounded-sm border p-2">
      <div className="flex items-center gap-2">
        <span className="text-muted-foreground flex-1 text-[11px] font-medium">{t('ai.spend.heading')}</span>
        {loading ? <Loader2Icon className="text-muted-foreground size-3 animate-spin" /> : null}
        <button
          type="button"
          className="border-border text-muted-foreground hover:text-foreground rounded-sm border px-1.5 py-0.5 text-[10px]"
          onClick={() => void load()}
        >
          {t('ai.spend.refresh')}
        </button>
      </div>
      {(['rolling', 'weekly', 'monthly'] as const)
        .filter((name) => meters[name] && typeof meters[name] === 'object')
        .map((name) => {
          const meter = meters[name] || {}
          const percent = Math.max(0, Math.min(100, Math.round(Number(meter.percent) || 0)))
          return (
            <div key={name} className="flex items-center gap-2 text-[10px]">
              <span className="text-muted-foreground w-14 shrink-0">{t(`ai.usage.${name}`)}</span>
              <span className="bg-foreground/10 h-1 flex-1 overflow-hidden rounded-full">
                <span className="bg-(--accent) block h-full" style={{ width: `${percent}%` }} />
              </span>
              <span className="w-8 text-end">{percent}%</span>
            </div>
          )
        })}
      {rows.length ? (
        <ul className="flex flex-col gap-0.5 text-[11px]">
          {rows.map((item) => (
            <li key={item.label} className="flex items-baseline gap-2">
              <span className="text-muted-foreground min-w-0 flex-1 truncate">{item.label}</span>
              <b className="shrink-0 font-medium">{item.value}</b>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-muted-foreground text-[11px]">—</p>
      )}
    </section>
  )
}
