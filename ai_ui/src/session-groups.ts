/* The session sidebar's grouping: one group per working folder, plus one bucket for
 * conversations whose folder is their own sandbox directory.
 *
 * Pure on purpose: the sidebar feeds it the thread-list rows and a node harness drives every
 * rule (order, search, collapse) without a browser. A conversation carries a folder LABEL and a
 * kind, never its absolute path, so a group key is built from what the server made public.
 */

export type SessionRow = {
  id: string
  title: string
  /** `/conversations` answers `group` | `folder` | `auto` | ''. */
  workspaceKind?: string
  workspaceLabel?: string
  /** Last activity in epoch milliseconds; the runtime's Date is converted by the caller. */
  lastMessageAt?: number
}

export type SessionGroup = {
  key: string
  label: string
  kind: 'group' | 'folder' | 'ungrouped'
  /** Indices into the rows array, in the order they should be painted. */
  indices: number[]
  /** False only for a collapsed group outside a search. */
  expanded: boolean
}

export type SessionGroups = {
  groups: SessionGroup[]
  /** One expanded group: no header is drawn, exactly the flat list the sidebar had before. */
  flat: boolean
  /** A query is filtering; collapsed state is ignored and every match is shown. */
  searching: boolean
}

/** The one bucket for chats whose folder is a private sandbox, not a project. */
export const UNGROUPED_KEY = '__ungrouped__'

export function sessionGroup(
  row: SessionRow,
  ungroupedLabel: string,
): Pick<SessionGroup, 'key' | 'label' | 'kind'> {
  const kind = String(row.workspaceKind || '')
  const label = String(row.workspaceLabel || '').trim()
  if (!label || kind === 'auto') return { key: UNGROUPED_KEY, label: ungroupedLabel, kind: 'ungrouped' }
  // The label is the group's identity: the browser is never given the absolute path. Two
  // different folders with the same basename therefore share one header, which reads better
  // than two identical headers and is the honest limit of what the browser knows.
  if (kind === 'group') return { key: `group:${label}`, label, kind: 'group' }
  return { key: `folder:${label}`, label, kind: 'folder' }
}

export function groupSessions(
  rows: readonly SessionRow[],
  options: {
    query?: string
    collapsed?: ReadonlySet<string>
    ungroupedLabel?: string
  } = {},
): SessionGroups {
  const query = String(options.query || '').trim().toLowerCase()
  const collapsed = options.collapsed ?? new Set<string>()
  const ungroupedLabel = options.ungroupedLabel || 'Ungrouped'
  const searching = query.length > 0

  const buckets = new Map<string, SessionGroup>()
  const latest = new Map<string, number>()
  rows.forEach((row, index) => {
    const identity = sessionGroup(row, ungroupedLabel)
    let group = buckets.get(identity.key)
    if (!group) {
      group = { ...identity, indices: [], expanded: true }
      buckets.set(identity.key, group)
    }
    group.indices.push(index)
    latest.set(identity.key, Math.max(latest.get(identity.key) ?? 0, row.lastMessageAt ?? 0))
  })

  // A real folder sorts by its newest conversation; the catch-all bucket stays last so a
  // project group is never pushed below the chats that have no folder.
  let groups = [...buckets.values()].sort((a, b) => {
    if (a.kind === 'ungrouped') return b.kind === 'ungrouped' ? 0 : 1
    if (b.kind === 'ungrouped') return -1
    return (latest.get(b.key) ?? 0) - (latest.get(a.key) ?? 0)
  })

  if (searching) {
    groups = groups.flatMap((group) => {
      // A folder-name hit shows the whole folder; a title hit shows only the matching rows.
      const labelHit = group.label.toLowerCase().includes(query)
      const indices = group.indices.filter(
        (index) => labelHit || String(rows[index]?.title || '').toLowerCase().includes(query),
      )
      return indices.length ? [{ ...group, indices }] : []
    })
  }

  const settled = groups.map((group) => ({
    ...group,
    expanded: searching || !collapsed.has(group.key),
  }))
  return {
    groups: settled,
    // A search keeps its headers: the folder a match belongs to is part of the answer. The flat
    // list is the everyday single-group case, which must look exactly like the old sidebar.
    flat: !searching && settled.length === 1 && settled[0].expanded,
    searching,
  }
}
