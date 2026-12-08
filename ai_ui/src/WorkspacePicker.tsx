/* The AI's working-folder chip: it opens the shared folder dialog, and the dialog asks the
 * server for every root and child (the browser never guesses a path).
 *
 * With a conversation open the choice binds THAT conversation, which is the folder the
 * assistant actually works in; a blank chat edits the default root new conversations start
 * from. Before this, the chip only ever wrote the account default while the open chat kept
 * its own bound folder, so choosing a folder appeared to do nothing.
 *
 * The chip never falls back to the account default for an open chat: that would name a folder
 * the assistant is not using. The cloud verdict is the server's (`/bootstrap` → `runtime.cloud`),
 * so a cloud host hides the chip instead of offering a door it refuses.
 */
import { useState } from 'react'

import { SessionFolderDialog } from './SessionFolderDialog'
import { t } from './i18n'
import type { Session } from './useAiSession'

export function WorkspacePicker({ session }: { session: Session }) {
  const [open, setOpen] = useState(false)
  const workspace = session.bootstrap?.workspace || {}
  const active = session.conversations.find((row) => row.id === session.activeId)
  if (session.cloud) return null
  const name = active
    ? active.workspace_kind === 'auto'
      ? t('ai.workspace.ownFolder')
      : active.workspace_label || ''
    : workspace.folder_name || ''
  return (
    <>
      <button
        type="button"
        data-slot="workspace-chip"
        className={
          'max-w-32 truncate rounded-sm border px-2 py-1 text-[11px] ' +
          (name ? 'border-border text-foreground' : 'border-border text-muted-foreground hover:text-foreground')
        }
        title={active ? active.workspace_label || name : String(workspace.folder || t('ai.workspace.title'))}
        onClick={() => setOpen(true)}
      >
        {name || t('ai.workspace.choose')}
      </button>
      <p className="text-muted-foreground text-[11px]">
        {session.activeId ? t('ai.workspace.appliesToChat') : t('ai.workspace.appliesToDefault')}
      </p>
      <SessionFolderDialog
        open={open}
        conversationId={session.activeId}
        onClose={() => setOpen(false)}
        onSaved={(saved) => {
          // A conversation binding answers its own row; the account default answers the
          // bootstrap snapshot the chip reads.
          if (saved.conversation) session.mergeConversation(saved.conversation)
          else if (saved.workspace) session.setWorkspace(saved.workspace)
        }}
      />
    </>
  )
}
