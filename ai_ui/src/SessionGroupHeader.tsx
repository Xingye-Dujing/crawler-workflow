/* One collapsible folder header in the session sidebar: the group's identity, how many rows it
 * holds, how many of them are waiting on an answer, and the two folder actions (new chat here,
 * and a drop target for a chat dragged out of another folder).
 *
 * The rows themselves stay in the thread list; this only reports what the reader did. */
import { useState } from 'react'
import { ChevronRightIcon, FolderIcon, InboxIcon, LayersIcon, PlusIcon } from 'lucide-react'

import { cn } from '@/lib/utils'
import { t } from '@/i18n'

import type { SessionGroup } from './session-groups'

/** The drag payload a row carries: its conversation id, nothing else. */
export const SESSION_DRAG_TYPE = 'application/x-cixi-session'

export function SessionGroupHeader({
  group,
  listId,
  onToggle,
  pending = 0,
  onNew,
  onDropSession,
  slot = 'aui_thread-list-group-label',
}: {
  group: SessionGroup
  listId: string
  onToggle: () => void
  /** Unanswered question cards in this folder's conversations. */
  pending?: number
  /** Absent for the ungrouped bucket: it is not a folder a chat can start in. */
  onNew?: () => void
  /** Absent when the group cannot receive a chat (ungrouped) or the host is a cloud one. */
  onDropSession?: (conversationId: string) => void
  /** The toggle's data-slot; a second surface (the archived list) names its own. */
  slot?: string
}) {
  const [over, setOver] = useState(false)
  const droppable = Boolean(onDropSession) && over
  return (
    <div
      data-slot="aui_thread-list-group-header"
      data-group={group.key}
      className={cn(
        'group/header flex items-center gap-0.5 rounded-md',
        droppable && 'bg-foreground/[0.06] ring-1 ring-inset ring-foreground/20',
      )}
      onDragOver={(event) => {
        if (!onDropSession) return
        if (!event.dataTransfer.types.includes(SESSION_DRAG_TYPE)) return
        // Claiming the drag is what makes a drop possible; the row sets "copy" for its own drags.
        event.preventDefault()
        event.dataTransfer.dropEffect = 'move'
        if (!over) setOver(true)
      }}
      onDragLeave={(event) => {
        // Leaving for a child of the header is not leaving the header.
        if (event.currentTarget.contains(event.relatedTarget as Node | null)) return
        setOver(false)
      }}
      onDrop={(event) => {
        setOver(false)
        if (!onDropSession) return
        const id = event.dataTransfer.getData(SESSION_DRAG_TYPE)
        if (!id) return
        event.preventDefault()
        onDropSession(id)
      }}
    >
      <button
        type="button"
        data-slot={slot}
        aria-expanded={group.expanded}
        aria-controls={listId}
        className="text-muted-foreground hover:text-foreground flex min-w-0 flex-1 items-center gap-1.5 rounded-md px-2.5 pt-3 pb-1 text-xs font-medium"
        onClick={onToggle}
      >
        <ChevronRightIcon
          aria-hidden
          className={cn(
            'size-3 shrink-0 transition-transform motion-reduce:transition-none',
            group.expanded && 'rotate-90',
          )}
        />
        {group.kind === 'group' ? (
          <LayersIcon aria-hidden className="size-3.5 shrink-0" />
        ) : group.kind === 'folder' ? (
          <FolderIcon aria-hidden className="size-3.5 shrink-0" />
        ) : (
          <InboxIcon aria-hidden className="size-3.5 shrink-0" />
        )}
        <span className="min-w-0 flex-1 truncate" title={group.label}>
          {group.label}
        </span>
        {pending ? (
          <span
            data-slot="aui_thread-list-group-pending"
            className="bg-(--accent) text-background min-w-3 rounded-full px-1 text-center text-[9px] leading-3"
            title={t('ai.sessionGroups.pending', { count: pending })}
          >
            {pending}
          </span>
        ) : null}
        <span className="shrink-0 tabular-nums opacity-70">{group.indices.length}</span>
      </button>
      {onNew ? (
        <button
          type="button"
          data-slot="aui_thread-list-group-new"
          className="text-muted-foreground hover:text-foreground hover:bg-muted me-1 rounded-md p-1 opacity-0 transition-opacity group-hover/header:opacity-100 focus-visible:opacity-100 motion-reduce:transition-none"
          aria-label={t('ai.sessionGroups.newHere', { name: group.label })}
          title={t('ai.sessionGroups.newHere', { name: group.label })}
          onClick={(event) => {
            event.stopPropagation()
            onNew()
          }}
        >
          <PlusIcon className="size-3.5" />
        </button>
      ) : null}
    </div>
  )
}
