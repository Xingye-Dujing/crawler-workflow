/* The shell store: which panel is open, which side surface is beside it, and the boot map.
 *
 * The server owns the durable layout (active panel, order, hidden ids); this store holds only what
 * the current page is looking at. Switching a panel writes the active id back with a PATCH, so a
 * reload (or the classic page) sees the same choice.
 */
import { create } from 'zustand'

import { productPatch } from '../api'
import { loadBoot, type BootMap, type PanelEntry } from './boot'

export type PanelParams = Record<string, unknown>

type ShellState = {
  boot: BootMap | null
  active: string
  side: string | null
  params: PanelParams
  loading: boolean
  error: string
  load: () => Promise<void>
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

export const usePanelStore = create<ShellState>((set, get) => ({
  boot: null,
  active: 'chat',
  side: null,
  params: {},
  loading: true,
  error: '',
  load: async () => {
    set({ loading: true, error: '' })
    try {
      const boot = await loadBoot('island')
      set({ boot, active: firstActive(boot), loading: false })
    } catch (failure) {
      set({ loading: false, error: (failure as Error).message })
    }
  },
  open: (id, params = {}) => {
    const current = get()
    if (current.boot) {
      const target = current.boot.entries.find((item) => item.id === id)
      if (!target) return
    }
    set({ active: id, params, side: id === 'chat' ? current.side : null })
    void productPatch('/api/panels/layout', { active: id }).catch(() => undefined)
  },
  toggleSide: (id) => set((state) => ({ side: state.side === id ? null : id })),
  closeSide: () => set({ side: null }),
  setLayout: async (patch) => {
    try {
      const boot = await productPatch<BootMap>('/api/panels/layout', patch)
      set({ boot, active: firstActive(boot) })
    } catch (failure) {
      set({ error: (failure as Error).message })
    }
  },
  entry: (id) => get().boot?.entries.find((item) => item.id === id),
}))
