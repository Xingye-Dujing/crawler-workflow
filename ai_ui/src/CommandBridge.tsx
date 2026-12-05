/* The page's commands, applied to this session. Mounted inside the runtime provider so it can
 * prefill the composer; it renders nothing. */
import { useEffect } from 'react'
import { useAui } from '@assistant-ui/react'

import { registerAiCommands, setAiBusy } from './commands'
import { loadPrefs, modelFor } from './prefs'
import { useSession, type StudioPreset } from './session-context'

export function CommandBridge({ onOpenStudio }: { onOpenStudio: (preset: StudioPreset) => void }) {
  const aui = useAui()
  const session = useSession()

  useEffect(() => setAiBusy(session.running), [session.running])

  useEffect(
    () =>
      registerAiCommands(async (command) => {
        if (command.type === 'ask') {
          session.newChat()
          if (command.dataset_id) {
            session.addReference({ kind: 'dataset', id: command.dataset_id, label: command.dataset_id })
          }
          if (command.run_id) session.addReference({ kind: 'run', id: command.run_id, label: command.run_id })
          if (command.prompt) aui.composer.setText(command.prompt)
          window.setTimeout(() => {
            document.querySelector<HTMLTextAreaElement>('.cixi-ai-root textarea')?.focus()
          }, 30)
          return
        }
        if (command.type === 'open-conversation') {
          if (command.follow) await session.followConversation(command.id)
          else await session.openConversation(command.id)
          return
        }
        if (command.type === 'studio') {
          onOpenStudio({ tab: command.tab })
          return
        }
        if (command.type === 'mount-group') {
          try {
            await session.mountGroup(command.id)
          } catch (failure) {
            session.fail((failure as Error).message)
          }
          return
        }
        if (command.type === 'provider') {
          const row = session.bootstrap?.providers?.find((item) => item.id === command.id)
          const prefs = loadPrefs()
          session.updateConfig({ provider: command.id, model: modelFor(row?.models, prefs.models[command.id] || '') })
          if (row?.local_only) await session.loadModels(command.id)
          return
        }
        if (command.type === 'model') {
          session.updateConfig({ model: command.id })
          return
        }
        if (command.type === 'skills') {
          session.updateConfig({ skills: command.ids })
        }
      }),
    [aui, onOpenStudio, session],
  )
  return null
}
