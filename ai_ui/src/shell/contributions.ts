/* Runtime contribution tables for the island: commands, artifact previews and tool cards.
 *
 * Built-in rows stay where they are written (the palette's own actions, `host.ts`'s apply chain,
 * `App.tsx`'s toolkit literal); these tables hold what a loaded client panel adds, keyed by an
 * OWNER so unloading a panel takes exactly its rows back. A duplicate is refused by name, never
 * silently replaced - the same rule as the server's ExtensionRegistry.
 */
import type { ToolCallMessagePartComponent } from '@assistant-ui/react'

import type { ArtifactHost } from '../host'
import type { Artifact } from '../model'

export type CommandRow = { id: string; title: string; hint?: string; run: () => void }

export type PreviewRow = {
  kind: string
  /** Returns the sentence the card shows; an empty string means the action was handed elsewhere. */
  apply: (artifact: Artifact, host: ArtifactHost, options: { run?: boolean; preview?: string }) => Promise<string>
}

export type ToolUIRow = { name: string; render: ToolCallMessagePartComponent }

/** What a client panel's module may export beside its component. */
export type PanelClientModule = {
  default?: unknown
  commands?: CommandRow[]
  previews?: PreviewRow[]
  toolUIs?: ToolUIRow[]
}

type Table = Map<string, unknown>
const TABLES: Record<string, Table> = {
  commands: new Map(),
  previews: new Map(),
  toolUIs: new Map(),
}
const OWNERS: Record<string, Map<string, string>> = {
  commands: new Map(),
  previews: new Map(),
  toolUIs: new Map(),
}

let version = 0
const listeners = new Set<() => void>()

function changed(): void {
  version += 1
  for (const listener of listeners) listener()
}

export function subscribeContributions(listener: () => void): () => void {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export function contributionsVersion(): number {
  return version
}

type ClientRow = { id?: string; kind?: string; name?: string }

/** The field each kind cannot work without: a row missing it would crash the shell later. */
const REQUIRED: Record<'commands' | 'previews' | 'toolUIs', string> = {
  commands: 'run',
  previews: 'apply',
  toolUIs: 'render',
}

function register(kind: 'commands' | 'previews' | 'toolUIs', rows: ClientRow[], owner: string): () => void {
  const table = TABLES[kind]
  const owners = OWNERS[kind]
  const holders = new Map<string, string>()
  /* Validate the WHOLE batch before inserting. A duplicate in the middle used to leave the rows
     before it in the table while the caller got no disposer (registration had thrown), so a
     refused module kept part of its cards. Also catches a name declared twice in one array. */
  const selected: { key: string; row: ClientRow }[] = []
  for (const row of rows || []) {
    const key = String(row.id || row.kind || row.name || '').trim()
    if (!key) throw new Error(`${kind} contribution needs a name`)
    if (holders.has(key) || table.has(key)) {
      const holder = holders.get(key) || owners.get(key) || 'the shell'
      throw new Error(`${kind} contribution ${key} is already owned by ${holder}`)
    }
    const required = REQUIRED[kind]
    if (typeof (row as Record<string, unknown>)[required] !== 'function') {
      throw new Error(`${kind} contribution ${key} has no ${required} function`)
    }
    holders.set(key, String(owner))
    selected.push({ key, row })
  }
  for (const { key, row } of selected) {
    table.set(key, row)
    owners.set(key, String(owner))
  }
  if (selected.length) changed()
  return () => {
    let removed = false
    for (const { key } of selected) {
      if (owners.get(key) !== owner) continue
      table.delete(key)
      owners.delete(key)
      removed = true
    }
    if (removed) changed()
  }
}

export function registerCommands(rows: CommandRow[], owner: string): () => void {
  return register('commands', rows, owner)
}

export function registerPreviews(rows: PreviewRow[], owner: string): () => void {
  return register('previews', rows, owner)
}

export function registerToolUIs(rows: ToolUIRow[], owner: string): () => void {
  return register('toolUIs', rows, owner)
}

export function registeredCommands(): CommandRow[] {
  return [...(TABLES.commands.values() as Iterable<CommandRow>)]
}

export function registeredToolUIs(): ToolUIRow[] {
  return [...(TABLES.toolUIs.values() as Iterable<ToolUIRow>)]
}

export function previewFor(kind: string): PreviewRow | undefined {
  return TABLES.previews.get(String(kind || '')) as PreviewRow | undefined
}

export function toolUIFor(name: string): ToolUIRow | undefined {
  return TABLES.toolUIs.get(String(name || '')) as ToolUIRow | undefined
}

/** One row of the toolkit `defineToolkit` accepts. A contributed card needs the same wrapper as
 *  a built-in one: the runtime resolves `entry.render`, so a bare function would never draw. */
export type ToolkitRow = { type: 'backend'; display: 'standalone'; render: ToolCallMessagePartComponent }

/** The toolkit's rows: the product's cards first, then whatever a loaded panel added.
 *  Built-ins win a name clash, so a contribution can add a card but never replace `present_artifact`. */
export function mergeToolUIs(
  builtins: Record<string, ToolkitRow>,
  contributed: ToolUIRow[] = registeredToolUIs(),
): Record<string, ToolkitRow> {
  const rows: Record<string, ToolkitRow> = { ...builtins }
  for (const row of contributed) {
    if (rows[row.name]) continue
    rows[row.name] = { type: 'backend', display: 'standalone', render: row.render }
  }
  return rows
}

/** Register everything a loaded client panel exported; the returned call takes it all back. */
export function registerClientModule(owner: string, module: PanelClientModule): () => void {
  const disposers: (() => void)[] = []
  try {
    if (Array.isArray(module.commands)) disposers.push(registerCommands(module.commands, owner))
    if (Array.isArray(module.previews)) disposers.push(registerPreviews(module.previews, owner))
    if (Array.isArray(module.toolUIs)) disposers.push(registerToolUIs(module.toolUIs, owner))
  } catch (failure) {
    for (const dispose of disposers) dispose()
    throw failure
  }
  return () => {
    for (const dispose of disposers) dispose()
  }
}
