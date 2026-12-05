/* The island's public door for the page.
 *
 * `window.CixiAiPanel` is what the shell (launcher, run links, dataset "ask", artifact group cards)
 * calls. It carries commands only: opening, asking about one object, switching the composer's
 * provider/model/skill, mounting an artifact group. Nothing here reaches into React state.
 */
import { runAiCommand } from './commands'

export type AskTarget = { prompt?: string; dataset_id?: string; run_id?: string }

export type AiPanelHandle = {
  command: (command: Parameters<typeof runAiCommand>[0]) => void
  askAbout: (target?: AskTarget) => void
  openStudio: (tab?: 'skills' | 'plugins' | 'python') => void
  mountArtifactGroup: (groupId: string) => void
  setProvider: (provider: string) => void
  setModel: (model: string) => void
  setSkills: (skills: string[]) => void
  /** A demo deep link widens the dock for one recording; transient, never written to prefs. */
  setWidth: (px: number) => void
}

export function installAiPanel(): AiPanelHandle {
  const handle: AiPanelHandle = {
    command: (command) => runAiCommand(command),
    askAbout: (target) =>
      runAiCommand({
        type: 'ask',
        prompt: String(target?.prompt || ''),
        dataset_id: target?.dataset_id ? String(target.dataset_id) : undefined,
        run_id: target?.run_id ? String(target.run_id) : undefined,
      }),
    openStudio: (tab) => runAiCommand({ type: 'studio', tab: tab || 'skills' }),
    mountArtifactGroup: (groupId) => runAiCommand({ type: 'mount-group', id: String(groupId || '') }),
    setProvider: (provider) => runAiCommand({ type: 'provider', id: String(provider || '') }),
    setModel: (model) => runAiCommand({ type: 'model', id: String(model || '') }),
    setSkills: (skills) => runAiCommand({ type: 'skills', ids: (skills || []).map(String) }),
    setWidth: (px) => {
      const width = Math.max(360, Math.min(900, Number(px) || 0))
      globalThis.dispatchEvent(new CustomEvent('cixi:ai-width', { detail: width }))
    },
  }
  ;(globalThis as { CixiAiPanel?: AiPanelHandle }).CixiAiPanel = handle
  return handle
}
