/* The shell store: which panel is open, which side surface is beside it, and the boot map.
 *
 * The server owns the durable layout (active panel, order, hidden ids); this store holds only what
 * the current page is looking at. Switching a panel writes the active id back with a PATCH, so a
 * reload (or the classic page) sees the same choice.
 */
import { create } from 'zustand'

import { productPatch } from '../api'
import { loadPrefs, savePrefs } from '../prefs'
import { loadBoot, type BootMap, type PanelEntry } from './boot'

export type PanelParams = Record<string, unknown>

type ShellState = {
  boot: BootMap | null
  active: string
  side: string | null
  /** What the active panel was opened on. */
  params: PanelParams
  /** Each panel keeps its own opening payload: a held panel must not be fed another panel's. */
  panelParams: Record<string, PanelParams>
  loading: boolean
  error: string
  load: () => Promise<void>
  refresh: () => Promise<void>
  open: (id: string, params?: PanelParams) => void
  toggleSide: (id: string) => void
  closeSide: () => void
  setLayout: (patch: Record<string, unknown>) => Promise<void>
  entry: (id: string) => PanelEntry | undefined
}

function firstActive(boot: BootMap): string {
  const wanted = boot.entries.find((item) => item.id === boot.active && item.enabled)
  return wanted ? wanted.id : 'chat'
}

/** A panel opened while the boot map is still in flight. The map's stored `active` is older than
 *  this choice and must not paint over it when the answer arrives. */
let picked = ''

export const usePanelStore = create<ShellState>((set, get) => ({
  boot: null,
  active: 'chat',
  // The drawer opens on first use, then follows the reader's last choice (persisted in prefs).
  side: loadPrefs().sessions ? 'sessions' : null,
  params: {},
  panelParams: {},
  loading: true,
  error: '',
  load: async () => {
    set({ loading: true, error: '' })
    try {
      const boot = await loadBoot('island')
      const chosen = picked
      picked = ''
      const keep = chosen && boot.entries.some((item) => item.id === chosen && item.enabled)
      set({ boot, active: keep ? chosen : firstActive(boot), loading: false })
    } catch (failure) {
      set({ loading: false, error: (failure as Error).message })
    }
  },
  /* A pack was installed, enabled or removed elsewhere: refetch the map but stay on the panel the
     reader is looking at. Only a panel that no longer exists (or is now off) hands back to chat. */
  refresh: async () => {
    try {
      const boot = await loadBoot('island')
      const current = get().active
      const keep = boot.entries.some((item) => item.id === current && item.enabled)
      set({ boot, active: keep ? current : firstActive(boot), error: '' })
    } catch (failure) {
      set({ error: (failure as Error).message })
    }
  },
  open: (id, params) => {
    const current = get()
    if (current.boot) {
      const target = current.boot.entries.find((item) => item.id === id)
      if (!target) return
    }
    /* A rail click carries no payload, and it must not erase the one the panel was opened on: the
       panel is still holding that editor. Only an explicit params argument replaces it. */
    const next = params ?? current.panelParams[id] ?? {}
    picked = id
    // Opening another panel hides the drawer for now; that is not the reader's "keep it closed"
    // choice, so it is not written to prefs (Settings must not permanently close the sidebar).
    set({
      active: id,
      params: next,
      panelParams: { ...current.panelParams, [id]: next },
      side: id === 'chat' ? current.side : null,
    })
    void productPatch('/api/panels/layout', { active: id }).catch(() => undefined)
  },
  toggleSide: (id) =>
    set((state) => {
      const side = state.side === id ? null : id
      savePrefs({ sessions: side === 'sessions' })
      return { side }
    }),
  closeSide: () => {
    savePrefs({ sessions: false })
    set({ side: null })
  },
  setLayout: async (patch) => {
    try {
      const boot = await productPatch<BootMap>('/api/panels/layout', patch)
      set({ boot, active: firstActive(boot), error: '' })
    } catch (failure) {
      set({ error: (failure as Error).message })
    }
  },
  entry: (id) => get().boot?.entries.find((item) => item.id === id),
}))
