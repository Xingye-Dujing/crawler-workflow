/* The panel boot map: the one wire between the server's catalogue and the island.
 *
 * The server composes declarations, the account layout and the host's capabilities into one map.
 * This module parses it strictly: a malformed row is refused here, by name, instead of reaching a
 * renderer that would fail somewhere less explainable. Nothing in the panel tree is mirrored here.
 */
import { productJson } from '../api'
import { t } from '../i18n'

export type Placement = {
  host: string
  region: string
  order: number
  renderer: string
  min_width: number
  required: boolean
}

export type Health = { state: string; reason?: string; detail?: string }

export type PanelEntry = {
  id: string
  owner: string
  title_key: string
  title: string
  description_key: string
  category: string
  enabled: boolean
  withheld: boolean
  in_profile: boolean
  health: Health
  placements: Placement[]
  capabilities: string[]
  permissions: string[]
  resources: string[]
  actions: string[]
  tools: string[]
  skills: string[]
  previews: string[]
  tool_uis: string[]
  commands: string[]
  events: string[]
  context_key: string
  local_only: boolean
  client: string
  schema: Record<string, unknown>
  order: number
}

export type BootMap = {
  api: number
  rev: string
  profile: string
  active: string
  environment: { kind: string; capabilities: Record<string, boolean> }
  entries: PanelEntry[]
  commands: string[]
  previews: string[]
  tool_uis: string[]
  profiles: { id: string; label_key: string }[]
  layout_error?: string
}

function object(value: unknown, what: string): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    throw new Error(t('panel.mapInvalid', { what }))
  }
  return value as Record<string, unknown>
}

function text(value: unknown, what: string): string {
  if (typeof value !== 'string' || !value) throw new Error(t('panel.mapInvalid', { what }))
  return value
}

function placement(value: unknown): Placement {
  const row = object(value, 'placement')
  return {
    host: text(row.host, 'placement.host'),
    region: text(row.region, 'placement.region'),
    order: Number(row.order || 0),
    renderer: text(row.renderer, 'placement.renderer'),
    min_width: Number(row.min_width || 0),
    required: Boolean(row.required),
  }
}

function entry(value: unknown): PanelEntry {
  const row = object(value, 'entry')
  const placements = Array.isArray(row.placements) ? row.placements.map(placement) : []
  if (!placements.length) throw new Error(t('panel.mapInvalid', { what: 'entry.placements' }))
  return {
    id: text(row.id, 'entry.id'),
    owner: String(row.owner || 'builtin'),
    title_key: String(row.title_key || ''),
    title: String(row.title || ''),
    description_key: String(row.description_key || ''),
    category: String(row.category || ''),
    enabled: Boolean(row.enabled),
    withheld: Boolean(row.withheld),
    in_profile: Boolean(row.in_profile),
    health: object(row.health || {}, 'entry.health') as Health,
    placements,
    capabilities: (row.capabilities as string[]) || [],
    permissions: (row.permissions as string[]) || [],
    resources: (row.resources as string[]) || [],
    actions: (row.actions as string[]) || [],
    tools: (row.tools as string[]) || [],
    skills: (row.skills as string[]) || [],
    previews: (row.previews as string[]) || [],
    tool_uis: (row.tool_uis as string[]) || [],
    commands: (row.commands as string[]) || [],
    events: (row.events as string[]) || [],
    context_key: String(row.context_key || ''),
    local_only: Boolean(row.local_only),
    client: String(row.client || ''),
    schema: (row.schema as Record<string, unknown>) || {},
    order: Number(row.order || 0),
  }
}

export function parseBoot(wire: unknown): BootMap {
  const row = object(wire, 'map')
  if (Number(row.api) !== 1) throw new Error(t('panel.mapInvalid', { what: 'api' }))
  const entries = Array.isArray(row.entries) ? row.entries.map(entry) : null
  if (!entries) throw new Error(t('panel.mapInvalid', { what: 'entries' }))
  const environment = object(row.environment || {}, 'environment')
  return {
    api: 1,
    rev: text(row.rev, 'rev'),
    profile: String(row.profile || ''),
    active: String(row.active || 'chat'),
    environment: {
      kind: String(environment.kind || ''),
      capabilities: (environment.capabilities as Record<string, boolean>) || {},
    },
    entries,
    commands: (row.commands as string[]) || [],
    previews: (row.previews as string[]) || [],
    tool_uis: (row.tool_uis as string[]) || [],
    profiles: (row.profiles as { id: string; label_key: string }[]) || [],
    layout_error: row.layout_error ? String(row.layout_error) : undefined,
  }
}

export async function loadBoot(host = 'island'): Promise<BootMap> {
  const wire = await productJson<unknown>(`/api/panels?host=${encodeURIComponent(host)}`)
  return parseBoot(wire)
}
