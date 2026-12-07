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

function register(kind: 'commands' | 'previews' | 'toolUIs', rows: { id?: string; kind?: string; name?: string }[], owner: string, reserved: Iterable<string>): () => void {
  const table = TABLES[kind]
  const owners = OWNERS[kind]
  const taken = new Set(reserved)
  const added: string[] = []
  for (const row of rows || []) {
    const key = String(row.id || row.kind || row.name || '').trim()
    if (!key) throw new Error(`${kind} contribution needs a name`)
    if (taken.has(key) || table.has(key)) {
      throw new Error(`${kind} contribution ${key} is already owned by ${owners.get(key) || 'the shell'}`)
    }
    table.set(key, row)
    owners.set(key, String(owner))
    added.push(key)
  }
  if (added.length) changed()
  return () => {
    let removed = false
    for (const key of added) {
      if (owners.get(key) !== owner) continue
      table.delete(key)
      owners.delete(key)
      removed = true
    }
    if (removed) changed()
  }
}

export function registerCommands(rows: CommandRow[], owner: string, reserved: Iterable<string> = []): () => void {
  return register('commands', rows, owner, reserved)
}

export function registerPreviews(rows: PreviewRow[], owner: string, reserved: Iterable<string> = []): () => void {
  return register('previews', rows, owner, reserved)
}

export function registerToolUIs(rows: ToolUIRow[], owner: string, reserved: Iterable<string> = []): () => void {
  return register('toolUIs', rows, owner, reserved)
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

export function unregisterOwner(owner: string): void {
  let removed = false
  for (const kind of Object.keys(TABLES)) {
    for (const key of [...OWNERS[kind].keys()]) {
      if (OWNERS[kind].get(key) !== owner) continue
      TABLES[kind].delete(key)
      OWNERS[kind].delete(key)
      removed = true
    }
  }
  if (removed) changed()
}

export function resetContributions(): void {
  for (const kind of Object.keys(TABLES)) {
    TABLES[kind].clear()
    OWNERS[kind].clear()
  }
  changed()
}
