import { createRoot } from 'react-dom/client'

import App from './App'
import { DockFrame } from './DockFrame'
import { installAiPanel } from './embed'
import './styles.css'

/** The catalogue lives in the product's own i18n files; the host page has already loaded them,
 *  the standalone preview appends the same three files before the first render. */
function loadCatalogues(): Promise<unknown> {
  const globals = globalThis as { I18N_CATALOGUES?: unknown[] }
  if (globals.I18N_CATALOGUES?.length) return Promise.resolve()
  const files = ['/js/i18n/nodes.js', '/js/i18n/misc.js', '/js/i18n/chrome.js', '/js/i18n/ai.js', '/js/i18n/shell.js']
  return Promise.all(
    files.map(
      (src) =>
        new Promise((resolve) => {
          const script = document.createElement('script')
          script.src = src
          script.onload = resolve
          script.onerror = resolve
          document.head.appendChild(script)
        }),
    ),
  )
}

void loadCatalogues().then(() => {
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
