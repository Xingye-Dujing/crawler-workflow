/* The page talks to the island in commands, not by reaching into React.
 *
 * The classic page (and, after the switch, index.html) owns entry points that are not part of a
 * conversation: "ask about this dataset", "open the run's trace", "open the skill editor". Each one
 * becomes one command here; the island's bridge applies it to the live session.
 *
 * A page entry point fires two things at once: it opens the dock and it sends the command. The dock
 * mounts its React tree one commit later, so the command arrives while no bridge exists yet — it is
 * held here and handed to the next registration. The hold is bounded: a command is a UI intent, and
 * an intent nobody acted on is stale, not a queue to replay forever.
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

/** How many commands may wait for the island to mount; the oldest are dropped first. */
const HOLD_LIMIT = 20

let handler: Handler | null = null
let held: AiCommand[] = []
let busy = false
/* Ctrl+K before the first open: the dock (and therefore App) is not mounted yet, so the shortcut
   has to be heard by DockFrame and handed forward once the island paints. */
let paletteRequested = false

export function registerAiCommands(next: Handler): () => void {
  handler = next
  const waiting = held
  held = []
  for (const command of waiting) void next(command)
  return () => {
    if (handler === next) handler = null
  }
}

export function runAiCommand(command: AiCommand): void {
  if (handler) {
    void handler(command)
    return
  }
  held.push(command)
  if (held.length > HOLD_LIMIT) held.shift()
}

/** Whether a turn is streaming; the page asks before it replaces a live transcript with a trace. */
export function setAiBusy(value: boolean): void {
  busy = Boolean(value)
}

export function aiBusy(): boolean {
  return busy
}

export function requestPalette(): void {
  paletteRequested = true
}

/** Consume the one pending Ctrl+K request; a request is a UI intent, not a queue. */
export function takePaletteRequest(): boolean {
  const value = paletteRequested
  paletteRequested = false
  return value
}
