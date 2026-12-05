#!/usr/bin/env node
/*
 * Install assistant-ui / shadcn registry items as source files.
 *
 * `npx shadcn add` cannot run in this workspace: the sandboxed npm refuses the
 * `--allow-scripts` flag the CLI passes to its dependency install. The registry
 * itself is plain JSON with the full file contents, so this script resolves the
 * item graph and writes the same files the CLI would, without touching npm.
 * Dependencies are printed for a normal `npm install`.
 *
 * Usage: node scripts/registry.mjs <item-url-or-name> [...]
 *   a bare name resolves to https://ui.shadcn.com/r/styles/base-nova/<name>.json
 */
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)))
const base = 'https://ui.shadcn.com/r/styles/base-nova'
const force = process.argv.includes('--force')
const items = process.argv.slice(2).filter((arg) => !arg.startsWith('--'))

function resolveUrl(item) {
  if (item.startsWith('http')) return item
  if (item.startsWith('@assistant-ui/')) return `https://r.assistant-ui.com/base/${item.slice('@assistant-ui/'.length)}.json`
  if (item.startsWith('r.assistant-ui.com/')) return `https://${item}`
  return `${base}/${item}.json`
}

const seen = new Set()
const dependencies = new Set()
const cssVars = {}

async function load(url) {
  if (seen.has(url)) return null
  seen.add(url)
  const response = await fetch(url)
  if (!response.ok) throw new Error(`${url}: HTTP ${response.status}`)
  return response.json()
}

async function walk(url) {
  const item = await load(url)
  if (!item) return
  for (const dependency of item.dependencies || []) dependencies.add(dependency)
  for (const dependency of item.registryDependencies || []) await walk(resolveUrl(dependency))
  Object.assign(cssVars, item.cssVars?.light || {}, item.cssVars?.dark || {})
  for (const file of item.files || []) {
    // shadcn's CLI rewrites a registry/<style>/ui/x.tsx path to components/ui/x.tsx; the
    // registry JSON itself keeps the source-tree path.
    const relative = file.path
      .replace(/^registry\/[^/]+\//, '')
      .replace(/^ui\//, 'components/ui/')
    const target = path.join(root, 'src', relative)
    await mkdir(path.dirname(target), { recursive: true })
    let content = file.content
    if (!force) {
      try {
        await readFile(target, 'utf8')
        console.log(`kept   ${file.path}`)
        continue
      } catch {
        // not installed yet
      }
    }
    await writeFile(target, content)
    console.log(`wrote  ${file.path}`)
  }
}

for (const item of items) await walk(resolveUrl(item))

if (dependencies.size) console.log(`\nnpm install ${[...dependencies].join(' ')}`)
if (Object.keys(cssVars).length) {
  console.log('\ncssVars (merge only what the theme does not already define):')
  for (const [key, value] of Object.entries(cssVars)) console.log(`  ${key}: ${value}`)
}
