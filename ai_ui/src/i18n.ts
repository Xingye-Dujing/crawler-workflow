/* The panel's words come from the product catalogue, never from a second table.
 *
 * In the app page `app.js` already merged every i18n domain; the standalone /ai2 preview loads
 * `js/i18n/ai.js` before this bundle, so both read the same `I18N_CATALOGUES` array. A key the
 * catalogue does not know is shown verbatim (development) or in the other language (translation
 * gap), exactly like the classic scripts.
 */
type Catalogue = { name?: string; en?: Record<string, string>; zh?: Record<string, string> }

const catalogues = () => (globalThis as { I18N_CATALOGUES?: Catalogue[] }).I18N_CATALOGUES ?? []

function merged(): Record<'en' | 'zh', Record<string, string>> {
  const out = { en: {} as Record<string, string>, zh: {} as Record<string, string> }
  for (const catalogue of catalogues()) {
    Object.assign(out.en, catalogue.en ?? {})
    Object.assign(out.zh, catalogue.zh ?? {})
  }
  return out
}

export function lang(): 'en' | 'zh' {
  const value = document.body.dataset.lang || (document.documentElement.lang.startsWith('zh') ? 'zh' : 'en')
  return value === 'en' ? 'en' : 'zh'
}

export function has(key: string): boolean {
  return Object.prototype.hasOwnProperty.call(merged()[lang()], key)
}

export function t(key: string, vars?: Record<string, string | number>): string {
  const dict = merged()
  const current = lang()
  let text = dict[current][key]
  if (text === undefined) {
    const other = dict[current === 'en' ? 'zh' : 'en']
    text = other[key] ?? key
  }
  for (const [name, value] of Object.entries(vars ?? {})) text = text.split(`{${name}}`).join(String(value))
  return text
}
