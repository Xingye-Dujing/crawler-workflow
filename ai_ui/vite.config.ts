import { createHash } from 'node:crypto'
import { readFileSync, readdirSync, writeFileSync } from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

const root = path.dirname(fileURLToPath(import.meta.url))
const outDir = path.resolve(root, '../backend/static/ai2')

function walk(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const full = path.join(dir, entry.name)
    return entry.isDirectory() ? walk(full) : [full]
  })
}

/** The committed bundle is an artifact a source checkout runs; its build must be current. */
function buildManifest(): Plugin {
  // Vite builds more than one environment and runs a plugin hook for each, so `closeBundle` can
  // fire before the HTML is written (reading it from disk answered ENOENT and failed the build).
  // The entry and its stylesheet are facts of the emitted bundle, not of the HTML file: take them
  // from the entry chunk and write the manifest once that chunk is known.
  let entry = ''
  let style = ''
  return {
    name: 'cixi-ai2-manifest',
    generateBundle(_options, bundle) {
      for (const output of Object.values(bundle)) {
        if (output.type !== 'chunk' || !output.isEntry) continue
        entry = output.fileName
        const css = (output as { viteMetadata?: { importedCss?: Set<string> } }).viteMetadata?.importedCss
        if (css && css.size) style = [...css][0]
      }
    },
    closeBundle() {
      if (!entry) return
      const digest = createHash('sha256')
      const files = [...walk(path.join(root, 'src')).sort()]
      for (const file of files) {
        digest.update(path.relative(root, file).split(path.sep).join('/'))
        digest.update(readFileSync(file))
      }
      for (const file of ['package.json', 'package-lock.json']) {
        digest.update(file)
        digest.update(readFileSync(path.join(root, file)))
      }
      // The classic page mounts the island through stable Flask routes; they read these names.
      writeFileSync(
        path.join(outDir, 'build.json'),
        JSON.stringify({ hash: digest.digest('hex'), files: files.length, entry, style }, null, 2) + '\n',
      )
    },
  }
}

// Relative asset URLs keep the preview and the island pointer working under both `/ai2` and the
// `/crawler/ai2` subpath the reverse proxy serves; the island shim imports `../ai2/<entry>`.
export default defineConfig({
  plugins: [react(), tailwindcss(), buildManifest()],
  base: './',
  resolve: {
    alias: { '@': path.resolve(root, 'src') },
  },
  build: {
    outDir,
    emptyOutDir: true,
    rollupOptions: {
      output: {
        // One 1.2 MB entry put the final chunk over the 1 MiB boundary at which esbuild's JS API
        // writes its input to a temp file; on Windows that temp file cannot always be removed and
        // the whole build fails with EPERM. The boundary is measured on the code BEFORE minifying,
        // so the split is per package: each dependency then stays far below it, and the browser
        // caches vendor code across panel releases.
        manualChunks(id: string) {
          const found = /node_modules[\\/]((?:@[^\\/]+[\\/])?[^\\/]+)/.exec(id)
          if (!found) return undefined
          return `npm-${found[1].replace(/[\\/]/g, '-').replace('@', '')}`
        },
      },
    },
  },
  server: {
    proxy: { '/api': 'http://127.0.0.1:5000' },
  },
})
