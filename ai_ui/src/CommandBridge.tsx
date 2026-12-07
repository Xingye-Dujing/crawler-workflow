/* The page's commands, applied to this session. Mounted inside the runtime provider so it can
 * prefill the composer; it renders nothing. */
import { useEffect } from 'react'
import { useAui } from '@assistant-ui/react'

import { registerAiCommands, setAiBusy } from './commands'
import { loadPrefs, modelFor } from './prefs'
import { useSession } from './session-context'
import { usePanelStore } from './shell/store'

export function CommandBridge() {
  const aui = useAui()
  const session = useSession()
  const open = usePanelStore((state) => state.open)

  useEffect(() => {
    setAiBusy(session.running)
    return () => setAiBusy(false)
  }, [session.running])

  useEffect(
    () =>
      registerAiCommands(async (command) => {
        if (command.type === 'ask') {
          open('chat')
          session.newChat()
          if (command.dataset_id) {
            session.addReference({ kind: 'dataset', id: command.dataset_id, label: command.dataset_id })
          }
          if (command.run_id) session.addReference({ kind: 'run', id: command.run_id, label: command.run_id })
          if (command.prompt) aui.composer.setText(command.prompt)
          // The boot map / panel tree may still be mounting when the command arrives; focus the
          // composer as soon as it exists instead of losing the focus to a fixed 30 ms guess.
          let attempt = 0
          const focusComposer = () => {
            const input = document.querySelector<HTMLTextAreaElement>('.cixi-ai-root textarea')
            if (input) {
              input.focus()
              return
            }
            attempt += 1
            if (attempt < 40) window.setTimeout(focusComposer, 50)
          }
          window.setTimeout(focusComposer, 30)
          return
        }
        if (command.type === 'open-conversation') {
          open('chat')
          if (command.follow) await session.followConversation(command.id)
          else await session.openConversation(command.id)
          return
        }
        if (command.type === 'panel') {
          open(command.id, command.params || {})
          return
        }
        if (command.type === 'mount-group') {
          // The group is pinned to the conversation; the reader must land on the chat that uses it.
          open('chat')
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
    [aui, open, session],
  )
  return null
}
