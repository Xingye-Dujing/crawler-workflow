/* The dock: the panel is a right-side surface, not a page.
 *
 * The same island fills the whole page on `/ai2` and a 520px dock when the classic page mounts it.
 * Width, full screen and the pin are the browser's choice and live in the same localStorage entry
 * the classic panel used, so switching between the two never resets a size.
 */
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from 'react'

import { requestPalette } from './commands'
import { t } from './i18n'
import { loadPrefs, savePrefs } from './prefs'

export type Shell = {
  mode: 'page' | 'dock'
  pinned: boolean
  full: boolean
  /** Whether the island is on screen. A closed dock keeps the session alive but must not poll. */
  visible: boolean
  /** Reveal the dock (the page's entry points and a palette shortcut use it). */
  show: () => void
  togglePin: () => void
  toggleFull: () => void
  close: () => void
}

export const ShellContext = createContext<Shell>({
  mode: 'page',
  pinned: false,
  full: false,
  visible: true,
  show: () => {},
  togglePin: () => {},
  toggleFull: () => {},
  close: () => {},
})

export function useShell(): Shell {
  return useContext(ShellContext)
}

const clampWidth = (value: number) => Math.max(360, Math.min(900, Number(value) || 520))

export function DockFrame({ children, standalone = false }: { children: ReactNode; standalone?: boolean }) {
  const [width, setWidth] = useState(() => clampWidth(loadPrefs().width))
  const [full, setFull] = useState(() => Boolean(loadPrefs().full))
  const [pinned, setPinned] = useState(() => Boolean(loadPrefs().pinned))
  const [open, setOpen] = useState(() => (standalone ? true : Boolean(loadPrefs().open)))
  //: Once opened, the island stays mounted while closed: closing it must put it away, not throw
  //: away the draft, the queue and the reattached stream.
  const [mounted, setMounted] = useState(() => standalone || Boolean(loadPrefs().open))
  const widthRef = useRef(width)
  widthRef.current = width
  const openRef = useRef(open)
  openRef.current = open
  const dockRef = useRef<HTMLElement | null>(null)

  /* The dock is a fixed right-hand surface; on the product page the top menu and status bar span
     the full window, so their right end sat underneath it. Publish the width and let their own
     stylesheets keep their content inside the uncovered part. Full screen is modal: no inset. */
  useEffect(() => {
    if (standalone) return undefined
    const body = document.body
    body.classList.toggle('ai-dock-open', open && !full)
    body.style.setProperty('--ai-dock-width', `${width}px`)
    return () => {
      body.classList.remove('ai-dock-open')
      body.style.removeProperty('--ai-dock-width')
    }
  }, [full, open, standalone, width])

  const show = useCallback(() => {
    setMounted(true)
    setOpen(true)
    if (!standalone) savePrefs({ open: true })
  }, [standalone])

  const close = useCallback(() => {
    setOpen(false)
    // A full-screen dock that is closed must not reopen covering the whole page.
    setFull(false)
    if (!standalone) savePrefs({ open: false, full: false })
  }, [standalone])

  const togglePin = useCallback(() => {
    setPinned((value) => {
      savePrefs({ pinned: !value })
      return !value
    })
  }, [])

  const toggleFull = useCallback(() => {
    setFull((value) => {
      savePrefs({ full: !value })
      return !value
    })
  }, [])

  useEffect(() => {
    // Before the first open the island (and its palette) is not mounted. DockFrame is, so it hears
    // Ctrl+K, reveals the dock and hands the palette intent to the panel that is about to mount.
    const onPalette = (event: KeyboardEvent) => {
      if (!(event.metaKey || event.ctrlKey) || event.key.toLowerCase() !== 'k' || openRef.current) return
      event.preventDefault()
      show()
      requestPalette()
    }
    window.addEventListener('keydown', onPalette)
    return () => window.removeEventListener('keydown', onPalette)
  }, [show])

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'Escape' || !full || !open) return
      // Escape belongs to the topmost layer: a dialog, a library popup or the command palette
      // closes itself, and must not also drop the dock out of full screen. A closed library portal
      // can still be in the document, so "open" means it has a box and is not hidden.
      if (event.defaultPrevented) return
      const openLayer = (selector: string) =>
        Array.from(document.querySelectorAll<HTMLElement>(selector)).some((element) => {
          const style = getComputedStyle(element)
          return style.display !== 'none' && style.visibility !== 'hidden' && element.getClientRects().length > 0
        })
      const target = event.target
      if (
        target instanceof Element &&
        target.closest(
          '[data-slot="dialog-content"], [data-radix-popper-content-wrapper], [data-base-ui-portal], [data-slot="ai-command-palette"], #dialog-overlay.open, #dialog-box',
        )
      ) {
        return
      }
      if (
        openLayer(
          '[data-slot="dialog-content"], [data-radix-popper-content-wrapper], [data-base-ui-portal], [data-slot="ai-command-palette"], #dialog-overlay.open, #dialog-box',
        )
      ) {
        return
      }
      toggleFull()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [full, open, toggleFull])

  /* The page's launcher and entry points open/close the dock; a command that needs the panel first
     reveals it. Outside a press gives the page back, exactly as the classic dock did. */
  useEffect(() => {
    const onOpen = () => show()
    const onClose = () => close()
    const onToggle = () => (openRef.current ? close() : show())
    globalThis.addEventListener('cixi:ai-open', onOpen)
    globalThis.addEventListener('cixi:ai-close', onClose)
    globalThis.addEventListener('cixi:ai-toggle', onToggle)
    return () => {
      globalThis.removeEventListener('cixi:ai-open', onOpen)
      globalThis.removeEventListener('cixi:ai-close', onClose)
      globalThis.removeEventListener('cixi:ai-toggle', onToggle)
    }
  }, [close, show])

  useEffect(() => {
    if (standalone || !open || pinned) return
    const onDown = (event: PointerEvent) => {
      const target = event.target as HTMLElement | null
      if (!target || typeof target.closest !== 'function') return
      if (dockRef.current?.contains(target)) return
      if (target.closest('#btn-ai-workspace, #dialog-overlay, #dialog-box')) return
      if (target.closest('[data-slot="ai-dock-launcher"]')) return
      // A drag begins with a pointerdown on the source row. Closing here removed the drop target
      // before dragover, so a dataset could never be dropped on the assistant.
      if (target.closest('[draggable="true"]')) return
      // A library menu/tooltip portals to <body>, so it is outside the dock element even though it
      // belongs to the panel. Closing the dock on its first pointerdown unmounted the menu before
      // the click could land: 更多 opened, then “Rename” did nothing.
      if (target.closest('[data-radix-popper-content-wrapper], [data-base-ui-portal]')) return
      if (target.closest('[data-slot$="-content"]')) return
      if (target.closest('[data-slot="dialog-overlay"], [data-slot="dialog-content"]')) return
      // The page upgrades a <select> it owns into `.cselect` and renders the option menu into
      // <body>, so a pick looks like a press outside the dock: the workspace vanished and the
      // option could never be chosen. The picker belongs to the panel; its press is not a dismissal.
      if (target.closest('.cselect, .cselect-menu, .cselect-trigger')) return
      // A native <select> opens a list the browser owns: the option click arrives at page
      // coordinates outside the dock even though the picker belongs to the panel, so choosing a
      // provider closed the whole workspace.
      if (document.activeElement instanceof HTMLSelectElement) return
      if (target.closest('select')) return
      // Dismissing a layer closes ONE layer: while a popup is open, an outside click belongs to it,
      // not to the dock. Otherwise opening 导出为 Markdown and clicking anywhere made the whole
      // workspace vanish instead of just the menu.
      if (document.querySelector('[data-radix-popper-content-wrapper], [data-base-ui-portal]')) return
      if (document.querySelector('[data-slot="dialog-content"]')) return
      if (document.querySelector('.cselect-menu.open')) return
      close()
    }
    document.addEventListener('pointerdown', onDown, true)
    return () => document.removeEventListener('pointerdown', onDown, true)
  }, [close, open, pinned, standalone])

  useEffect(() => {
    const onWidth = (event: Event) => setWidth(clampWidth(Number((event as CustomEvent).detail) || 0))
    globalThis.addEventListener('cixi:ai-width', onWidth)
    return () => globalThis.removeEventListener('cixi:ai-width', onWidth)
  }, [])

  const startDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    event.preventDefault()
    const startX = event.clientX
    const startWidth = widthRef.current
    const move = (moveEvent: PointerEvent) => {
      setWidth(clampWidth(startWidth + (startX - moveEvent.clientX)))
    }
    const up = () => {
      savePrefs({ width: widthRef.current })
      document.removeEventListener('pointermove', move)
      document.removeEventListener('pointerup', up)
      document.removeEventListener('pointercancel', up)
    }
    const grip = event.currentTarget
    if (grip.setPointerCapture) {
      try {
        grip.setPointerCapture(event.pointerId)
      } catch {
        // a synthetic or already-released pointer must not abort the drag
      }
    }
    document.addEventListener('pointermove', move)
    document.addEventListener('pointerup', up)
    document.addEventListener('pointercancel', up)
  }

  const onKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return
    event.preventDefault()
    const next = clampWidth(width + (event.key === 'ArrowLeft' ? 20 : -20))
    setWidth(next)
    savePrefs({ width: next })
  }

  const shell: Shell = { mode: 'dock', pinned, full, visible: open, show, togglePin, toggleFull, close }

  return (
    <ShellContext.Provider value={shell}>
      {mounted ? (
        <aside
          ref={dockRef}
          data-slot="ai-dock"
          aria-hidden={open ? undefined : true}
          className={'cixi-ai-dock' + (full ? ' full' : '')}
          style={{
            ...(full ? {} : { width: `${width}px` }),
            ...(open ? {} : { display: 'none' }),
          }}
          aria-label={t('ai.title')}
        >
          <div
            data-slot="ai-dock-resizer"
            role="separator"
            tabIndex={0}
            aria-orientation="vertical"
            aria-label={t('ai.resize')}
            aria-valuemin={360}
            aria-valuemax={900}
            aria-valuenow={width}
            className="cixi-ai-resizer"
            onPointerDown={startDrag}
            onKeyDown={onKeyDown}
          />
          <div className="cixi-ai-dock-body">{children}</div>
        </aside>
      ) : null}
      {standalone && !open ? (
        <button type="button" data-slot="ai-dock-launcher" className="cixi-ai-launcher" onClick={show}>
          {t('ai.title')}
        </button>
      ) : null}
    </ShellContext.Provider>
  )
}
