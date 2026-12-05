/* Browser-local AI preferences, shared with the classic panel during the migration.
 *
 * The key stays `crawler_ai_workspace`, so a key typed in either panel is the same key and the
 * server never receives one outside a request body.
 */
export type Prefs = {
  provider: string
  models: Record<string, string>
  keys: Record<string, string>
  thinking: boolean
  thinkingLocal: boolean
  search: boolean
  skills: string[]
  scope: string
  conversation: string
  localOnly: boolean
  /* The dock chrome, shared with the classic panel: the same browser keeps its width and view. */
  width: number
  full: boolean
  pinned: boolean
}

const STORAGE_KEY = 'crawler_ai_workspace'

const DEFAULTS: Prefs = {
  provider: 'deepseek',
  models: {},
  keys: {},
  thinking: true,
  thinkingLocal: false,
  search: true,
  skills: [],
  scope: 'summary',
  conversation: '',
  localOnly: false,
  width: 520,
  full: false,
  pinned: false,
}

export function loadPrefs(): Prefs {
  let raw: Partial<Prefs> = {}
  try {
    raw = JSON.parse(localStorage.getItem(STORAGE_KEY) || '{}') as Partial<Prefs>
  } catch {
    raw = {}
  }
  const prefs: Prefs = {
    ...DEFAULTS,
    ...raw,
    models: { ...DEFAULTS.models, ...(raw.models || {}) },
    keys: { ...DEFAULTS.keys, ...(raw.keys || {}) },
  }
  try {
    const legacy = JSON.parse(localStorage.getItem('crawler_llm') || '{}') as {
      openrouter?: { api_key?: string; model?: string }
    }
    if (legacy.openrouter?.api_key && !prefs.keys.openrouter) prefs.keys.openrouter = legacy.openrouter.api_key
    if (legacy.openrouter?.model && !prefs.models.openrouter) prefs.models.openrouter = legacy.openrouter.model
  } catch {
    // a broken legacy value is not a reason to lose the new settings
  }
  if (typeof prefs.provider !== 'string' || !prefs.provider.trim()) prefs.provider = DEFAULTS.provider
  return prefs
}

export function savePrefs(patch: Partial<Prefs>): Prefs {
  const next = { ...loadPrefs(), ...patch }
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(next))
  } catch {
    // storage denied: this session still works from the in-memory copy
  }
  return next
}

export function keyFor(provider: string): string {
  return loadPrefs().keys[provider] || ''
}

export function setKey(provider: string, key: string) {
  const prefs = loadPrefs()
  savePrefs({ keys: { ...prefs.keys, [provider]: key } })
}
