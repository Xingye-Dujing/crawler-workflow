/* One composer draft per conversation.
 *
 * assistant-ui owns the composer inside the thread runtime, and that runtime is disposed the moment
 * the reader switches conversations — so whatever was typed dies with it. Keep the text here,
 * keyed by the conversation it belongs to: switching back restores that conversation's own draft,
 * and typing in a new chat never leaks into an existing one.
 *
 * The runtime is the source of truth for WHEN the switch landed: `threadId` only matches the new
 * key after the old thread (and its composer) is gone. Restoring before that wrote into the composer
 * about to be disposed.
 */
import { useEffect, useRef } from 'react'
import { useAui, useAuiState } from '@assistant-ui/react'

import { NEW_CHAT_ID, type Session } from './useAiSession'

/** conversation id (or {@link NEW_CHAT_ID}) -> the text the reader left in that composer. */
const drafts = new Map<string, string>()

/** A send consumes its draft; a later "new chat" must not resurrect it. */
export function clearComposerDraft(conversation: string): void {
  drafts.delete(conversation || NEW_CHAT_ID)
}

export function ComposerDrafts({ session }: { session: Session }) {
  const aui = useAui()
  const text = useAuiState((state) => state.composer.text)
  const key = session.activeId || NEW_CHAT_ID
  //: The conversation whose composer the text may be saved from. While a switch is in flight the
  //: visible text still belongs to the conversation being left.
  const ready = useRef(key)

  useEffect(() => {
    if (ready.current !== key) return
    if (aui.threads.getState().mainThreadId !== key) return
    drafts.set(key, text)
  }, [aui, key, text])

  useEffect(() => {
    if (ready.current === key) return
    const wanted = drafts.get(key) ?? ''
    let frame = 0
    let handle = 0
    const apply = () => {
      // The old runtime may still be the main thread for a frame; writing now would target the
      // composer that is about to be disposed.
      if (aui.threads.getState().mainThreadId !== key) {
        if (frame++ < 60) handle = window.requestAnimationFrame(apply)
        return
      }
      const current = aui.composer.getState().text
      if (!current && wanted) aui.composer.setText(wanted)
      else if (current && current !== wanted) drafts.set(key, current)
      ready.current = key
    }
    handle = window.requestAnimationFrame(apply)
    return () => {
      if (handle) window.cancelAnimationFrame(handle)
    }
  }, [aui, key])

  return null
}
