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
  search: boolean
  skills: string[]
  conversation: string
  /** The account the stored conversation id belongs to (`/bootstrap` reports it). */
  account: string
  localOnly: boolean
  /* The external agent a new turn runs on, and the permission scope the owner last chose. */
  runtime: string
  runtimeScope: string
  /* The dock chrome, shared with the classic panel: the same browser keeps its width and view. */
  width: number
  full: boolean
  pinned: boolean
  open: boolean
  /* The conversation drawer: open on first use, then whatever the reader last chose. */
  sessions: boolean
  /* Collapsed sidebar groups per account: a folder is a group, and the reader's collapse
     choice survives a reload. Keyed by account because a browser may sign into several. */
  collapsedGroups: Record<string, string[]>
}

const STORAGE_KEY = 'crawler_ai_workspace'

const DEFAULTS: Prefs = {
  provider: 'deepseek',
  models: {},
  keys: {},
  thinking: true,
  search: true,
  skills: [],
  conversation: '',
  account: '',
  localOnly: false,
  runtime: '',
  runtimeScope: 'read',
  width: 520,
  full: false,
  pinned: false,
  open: false,
  sessions: true,
  collapsedGroups: {},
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
    collapsedGroups: { ...DEFAULTS.collapsedGroups, ...(raw.collapsedGroups || {}) },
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

/** A stored model the catalogue no longer serves is replaced by its first row: a `<select>` whose
 *  value is not among its options shows blank and the next send names a model that is gone. */
export function modelFor(models: { id: string }[] | undefined, stored: string): string {
  if (stored && (!models?.length || models.some((row) => row.id === stored))) return stored
  return models?.[0]?.id || stored || ''
}

export function setKey(provider: string, key: string) {
  const prefs = loadPrefs()
  savePrefs({ keys: { ...prefs.keys, [provider]: key } })
}

/** The sidebar groups this account has collapsed; one browser may hold several accounts. */
export function collapsedGroups(account: string): string[] {
  return loadPrefs().collapsedGroups[account || 'default'] || []
}

export function saveCollapsedGroups(account: string, keys: string[]): void {
  const prefs = loadPrefs()
  // A folder that was deleted leaves a key nothing can ever unfold. The list is capped rather
  // than swept (the page does not hold the full folder list here), so storage stays small.
  const keeping = keys.slice(-200)
  savePrefs({ collapsedGroups: { ...prefs.collapsedGroups, [account || 'default']: keeping } })
}
