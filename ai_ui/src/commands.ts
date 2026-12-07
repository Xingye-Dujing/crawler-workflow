/* The page talks to the island in commands, not by reaching into React.
 *
 * The classic page (and, after the switch, index.html) owns entry points that are not part of a
 * conversation: "ask about this dataset", "open the run's trace", "open the skill editor". Each one
 * becomes one command here; the island's bridge applies it to the live session. A command that
 * arrives before the island mounted is dropped, never queued forever.
 */
export type AiCommand =
  | { type: 'ask'; prompt?: string; dataset_id?: string; run_id?: string }
  | { type: 'open-conversation'; id: string; follow?: boolean }
  | { type: 'panel'; id: string; params?: Record<string, unknown> }
  | { type: 'provider'; id: string }
  | { type: 'model'; id: string }
  | { type: 'skills'; ids: string[] }
  | { type: 'mount-group'; id: string }

type Handler = (command: AiCommand) => void | Promise<void>

let handler: Handler | null = null
let busy = false

export function registerAiCommands(next: Handler): () => void {
  handler = next
  return () => {
    if (handler === next) handler = null
  }
}

export function runAiCommand(command: AiCommand): void {
  void handler?.(command)
}

/** Whether a turn is streaming; the page asks before it replaces a live transcript with a trace. */
export function setAiBusy(value: boolean): void {
  busy = Boolean(value)
}

export function aiBusy(): boolean {
  return busy
}
