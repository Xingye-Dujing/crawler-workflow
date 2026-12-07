/* The boot-map parser is the one gate between the server's catalogue and a renderer. This harness
 * bundles the REAL `shell/boot.ts` and proves it accepts a well-formed map and refuses a broken one
 * by name — a malformed row must not reach a panel. */
import { createRequire } from 'node:module'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const here = path.dirname(fileURLToPath(import.meta.url))
const root = path.resolve(here, '..', '..')
const require = createRequire(path.join(root, 'ai_ui', 'package.json'))
const esbuild = require('esbuild')

globalThis.document = { body: { dataset: { lang: 'en' } }, documentElement: { lang: 'en' } }
globalThis.I18N_CATALOGUES = [
    { name: 'shell', en: { 'panel.mapInvalid': 'the panel catalogue is unusable: {what}' }, zh: {} },
]

const built = await esbuild.build({
    entryPoints: [path.join(root, 'ai_ui', 'src', 'shell', 'boot.ts')],
    bundle: true,
    write: false,
    format: 'esm',
    platform: 'neutral',
    logLevel: 'silent',
})
const moduleUrl = 'data:text/javascript;base64,' + Buffer.from(built.outputFiles[0].text).toString('base64')
const { parseBoot } = await import(moduleUrl)

const failures = []
const check = (ok, message) => {
    if (!ok) failures.push(message)
}

const valid = {
    api: 1,
    rev: 'r1',
    profile: 'workspace',
    active: 'chat',
    environment: { kind: 'local_web', capabilities: {} },
    entries: [
        {
            id: 'chat',
            title_key: 'panel.chat.title',
            category: 'workspace',
            enabled: true,
            withheld: false,
            health: { state: 'active' },
            placements: [{ host: 'island', region: 'main', order: 0, renderer: 'chat', min_width: 0, required: true }],
            order: 0,
        },
    ],
}
const map = parseBoot(valid)
check(map.entries[0].id === 'chat', 'a valid row keeps its id')
check(map.active === 'chat', 'the map keeps the active panel')
check(map.rev === 'r1', 'the map keeps its revision')

for (const [wire, what] of [
    [{ ...valid, entries: 'not-a-list' }, 'entries'],
    [{ ...valid, api: 2 }, 'api'],
    [{ ...valid, entries: [{ ...valid.entries[0], placements: [] }] }, 'placements'],
]) {
    try {
        parseBoot(wire)
        check(false, 'a broken map was accepted: ' + what)
    } catch (error) {
        check(String(error.message).includes(what), 'the refusal names ' + what + ': ' + error.message)
    }
}

console.log(JSON.stringify({ ok: failures.length === 0, checks: 6, failures }, null, 2))
if (failures.length) process.exitCode = 1
