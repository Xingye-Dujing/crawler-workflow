import { createRoot } from 'react-dom/client'

import App from './App'
import './styles.css'

/** The catalogue lives in the product's own i18n files; the host page has already loaded them,
 *  the standalone preview appends the same three files before the first render. */
function loadCatalogues(): Promise<unknown> {
  const globals = globalThis as { I18N_CATALOGUES?: unknown[] }
  if (globals.I18N_CATALOGUES?.length) return Promise.resolve()
  const files = ['/js/i18n/nodes.js', '/js/i18n/misc.js', '/js/i18n/chrome.js', '/js/i18n/ai.js']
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
  const root = document.getElementById('root')
  if (root) createRoot(root).render(<App />)
})
