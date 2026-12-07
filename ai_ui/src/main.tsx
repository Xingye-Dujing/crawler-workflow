import { createRoot } from 'react-dom/client'

import App from './App'
import { DockFrame } from './DockFrame'
import { installAiPanel } from './embed'
import { pageBase } from './api'
import './styles.css'

/** The catalogue lives in the product's own i18n files; the host page has already loaded them,
 *  the standalone preview appends the same five domains before the first render. The prefix is
 *  the page's own, so `/crawler/ai2` reads `/crawler/js` rather than a neighbour's `/js`. */
function loadCatalogues(): Promise<unknown> {
  const globals = globalThis as { I18N_CATALOGUES?: unknown[] }
  if (globals.I18N_CATALOGUES?.length) return Promise.resolve()
  const base = pageBase()
  const files = ['nodes', 'misc', 'chrome', 'ai', 'shell']
  return Promise.all(
    files.map((name) => {
      const src = `${base}/js/i18n/${name}.js`
      return new Promise((resolve) => {
        const script = document.createElement('script')
        script.src = src
        script.onload = resolve
        script.onerror = resolve
        document.head.appendChild(script)
      })
    }),
  )
}

/** The product page patches `fetch` for its own `/api` calls and the subpath. The standalone
 *  preview has no app.js, so under `/crawler/ai2` it needs the same prefix for its JSON fetches;
 *  only the preview mounts `#root`, which keeps the two wrappers from stacking. */
function patchPreviewFetch(): void {
  const base = pageBase()
  if (!base || !document.getElementById('root') || typeof fetch !== 'function') return
  const native = globalThis.fetch.bind(globalThis)
  globalThis.fetch = ((input: RequestInfo | URL, init?: RequestInit) => {
    if (typeof input === 'string' && input.startsWith('/api/')) {
      return native(base + input, init)
    }
    return native(input, init)
  }) as typeof fetch
}

void loadCatalogues().then(() => {
  patchPreviewFetch()
  installAiPanel()
  const preview = document.getElementById('root')
  const product = document.getElementById('ai-root')
  const mount = preview || product
  if (!mount) return
  /* `/ai2` is the standalone page; `/ai2?chrome=dock` previews the dock. The product page mounts the
     dock itself, and nothing else differs between the three. */
  const query = new URLSearchParams(location.search).get('chrome') === 'dock'
  if (preview && !query) createRoot(preview).render(<App />)
  else createRoot(mount).render(<DockFrame standalone={Boolean(preview)}><App /></DockFrame>)
})
