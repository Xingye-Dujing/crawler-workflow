/* The island's public door for the page.
 *
 * `window.CixiAiPanel` is what the shell (launcher, run links, dataset "ask", artifact group cards)
 * calls. It carries commands only: opening, asking about one object, switching the composer's
 * provider/model/skill, mounting an artifact group. Nothing here reaches into React state.
 */
import { aiBusy, runAiCommand } from './commands'

export type AskTarget = { prompt?: string; dataset_id?: string; run_id?: string }

export type AiPanelHandle = {
  command: (command: Parameters<typeof runAiCommand>[0]) => void
  askAbout: (target?: AskTarget) => void
  openPanel: (id: string, params?: Record<string, unknown>) => void
  mountArtifactGroup: (groupId: string) => void
  setProvider: (provider: string) => void
  setModel: (model: string) => void
  setSkills: (skills: string[]) => void
  /** A demo deep link widens the dock for one recording; transient, never written to prefs. */
  setWidth: (px: number) => void
  open: () => void
  close: () => void
  toggle: () => void
  isBusy: () => boolean
}

export function installAiPanel(): AiPanelHandle {
  const reveal = () => globalThis.dispatchEvent(new CustomEvent('cixi:ai-open'))
  const handle: AiPanelHandle = {
    command: (command) => {
      // `open-conversation` is a page entry point: its command docstring promises it opens the
      // dock too. The other command shapes are composer presets and must not pop the panel open.
      if (command.type === 'open-conversation') reveal()
      runAiCommand(command)
    },
    askAbout: (target) => {
      reveal()
      runAiCommand({
        type: 'ask',
        prompt: String(target?.prompt || ''),
        dataset_id: target?.dataset_id ? String(target.dataset_id) : undefined,
        run_id: target?.run_id ? String(target.run_id) : undefined,
      })
    },
    openPanel: (id, params) => {
      reveal()
      runAiCommand({ type: 'panel', id: String(id || 'chat'), params })
    },
    mountArtifactGroup: (groupId) => {
      reveal()
      runAiCommand({ type: 'mount-group', id: String(groupId || '') })
    },
    setProvider: (provider) => runAiCommand({ type: 'provider', id: String(provider || '') }),
    setModel: (model) => runAiCommand({ type: 'model', id: String(model || '') }),
    setSkills: (skills) => runAiCommand({ type: 'skills', ids: (skills || []).map(String) }),
    setWidth: (px) => {
      const width = Math.max(360, Math.min(900, Number(px) || 0))
      globalThis.dispatchEvent(new CustomEvent('cixi:ai-width', { detail: width }))
    },
    open: reveal,
    close: () => globalThis.dispatchEvent(new CustomEvent('cixi:ai-close')),
    toggle: () => globalThis.dispatchEvent(new CustomEvent('cixi:ai-toggle')),
    isBusy: aiBusy,
  }
  ;(globalThis as { CixiAiPanel?: AiPanelHandle }).CixiAiPanel = handle
  /* Calls the page made before this module evaluated (`ai-bridge.js` holds them). The dock mounts
     on the first commit, so replay after that frame rather than into an empty root. */
  const queued = (globalThis as { __cixiAiPending?: { name: string; args: unknown[] }[] }).__cixiAiPending
  ;(globalThis as { __cixiAiPending?: unknown[] }).__cixiAiPending = []
  if (queued?.length) {
    const replay = () => {
      for (const call of queued) {
        const method = (handle as unknown as Record<string, unknown>)[call.name]
        if (typeof method === 'function') (method as (...args: unknown[]) => void).apply(handle, call.args)
      }
    }
    if (typeof requestAnimationFrame === 'function') requestAnimationFrame(replay)
    else setTimeout(replay, 0)
  }
  return handle
}
