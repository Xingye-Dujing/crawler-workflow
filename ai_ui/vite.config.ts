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
  return {
    name: 'cixi-ai2-manifest',
    closeBundle() {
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
      const html = readFileSync(path.join(outDir, 'index.html'), 'utf8')
      const entry = /src="\/ai2\/([^"]+\.js)"/.exec(html)?.[1] || ''
      const style = /href="\/ai2\/([^"]+\.css)"/.exec(html)?.[1] || ''
      writeFileSync(
        path.join(outDir, 'build.json'),
        JSON.stringify({ hash: digest.digest('hex'), files: files.length, entry, style }, null, 2) + '\n',
      )
    },
  }
}

// The built page is served by Flask at /ai2; assets keep that prefix so one route is enough.
export default defineConfig({
  plugins: [react(), tailwindcss(), buildManifest()],
  base: '/ai2/',
  resolve: {
    alias: { '@': path.resolve(root, 'src') },
  },
  build: {
    outDir,
    emptyOutDir: true,
  },
  server: {
    proxy: { '/api': 'http://127.0.0.1:5000' },
  },
})
