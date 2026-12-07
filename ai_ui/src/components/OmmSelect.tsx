/* The OMM-ZEN dropdown, as a React control.
 *
 * The classic page enhances a native <select>; the island cannot use that enhancer because React
 * owns the node it would move. This component renders the same `.cselect` markup and behaviour
 * (trigger, body-portaled menu, flip, disabled rows, keyboard), so one design language serves both
 * surfaces — the CSS in `css/controls.css` is the shared source of truth, never a second style.
 */
import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react'
import { createPortal } from 'react-dom'

import { cn } from '@/lib/utils'

export type OmmOption = { value: string; label: string; disabled?: boolean; title?: string }

type Placement = { left: number; top: number; width: number; ready: boolean }

const MENU_MAX_WIDTH = 340

export function OmmSelect({
  value,
  options,
  onChange,
  onOpen,
  label,
  title,
  className,
  disabled = false,
  dataSlot,
  placeholder = '',
}: {
  value: string
  options: OmmOption[]
  onChange: (value: string) => void
  onOpen?: () => void
  label?: string
  title?: string
  className?: string
  disabled?: boolean
  dataSlot?: string
  placeholder?: string
}) {
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const [placement, setPlacement] = useState<Placement>({ left: 0, top: 0, width: 0, ready: false })
  const trigger = useRef<HTMLButtonElement>(null)
  const menu = useRef<HTMLDivElement>(null)
  const menuId = useId()
  const chosen = options.find((option) => option.value === value)
  const shown = chosen?.label || value || placeholder
  /* Stability matters: the menu's width follows its rows, so a content change must re-measure —
     but the array is rebuilt on every render, and depending on it would loop forever. */
  const signature = options.map((option) => `${option.value}:${option.label}:${option.disabled ? 1 : 0}`).join('|')

  const firstEnabled = useCallback(
    (from: number, step: number) => {
      if (!options.length) return -1
      for (let index = from; index >= 0 && index < options.length; index += step) {
        if (!options[index].disabled) return index
      }
      return -1
    },
    [options],
  )

  const place = useCallback(() => {
    const anchor = trigger.current
    const panel = menu.current
    if (!anchor || !panel) return
    const rect = anchor.getBoundingClientRect()
    const wanted = Math.max(rect.width, panel.scrollWidth || 0)
    const width = Math.max(rect.width, Math.min(wanted + 2, MENU_MAX_WIDTH, window.innerWidth - 12))
    const height = panel.offsetHeight || 0
    let top = rect.bottom + 3
    if (top + height > window.innerHeight - 6) top = Math.max(6, rect.top - height - 3)
    const left = Math.max(6, Math.min(rect.left, window.innerWidth - width - 8))
    panel.style.width = `${width}px`
    setPlacement({ left, top, width, ready: true })
  }, [])

  const show = useCallback(() => {
    if (disabled) return
    onOpen?.()
    const rect = trigger.current?.getBoundingClientRect()
    setPlacement({ left: rect?.left || 0, top: (rect?.bottom || 0) + 3, width: rect?.width || 0, ready: false })
    const current = options.findIndex((option) => option.value === value)
    setActive(current >= 0 && !options[current].disabled ? current : firstEnabled(0, 1))
    setOpen(true)
  }, [disabled, firstEnabled, onOpen, options, value])

  const close = useCallback((restoreFocus = false) => {
    setOpen(false)
    if (restoreFocus) trigger.current?.focus()
  }, [])

  /* Two passes: the first render has no measured height, so the layout effect flips and widens the
     menu before the browser paints it. */
  useLayoutEffect(() => {
    if (open) place()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, place, signature])

  useEffect(() => {
    if (!open) return undefined
    const onPointer = (event: PointerEvent) => {
      const target = event.target as Node | null
      if (menu.current?.contains(target) || trigger.current?.contains(target)) return
      setOpen(false)
    }
    const onScroll = () => place()
    document.addEventListener('pointerdown', onPointer, true)
    window.addEventListener('resize', onScroll)
    window.addEventListener('scroll', onScroll, true)
    return () => {
      document.removeEventListener('pointerdown', onPointer, true)
      window.removeEventListener('resize', onScroll)
      window.removeEventListener('scroll', onScroll, true)
    }
  }, [open, place])

  const choose = (index: number, stayOpen = false) => {
    const option = options[index]
    if (!option || option.disabled) return
    if (option.value !== value) onChange(option.value)
    if (!stayOpen) close(true)
  }

  const move = (step: number) => {
    const next = firstEnabled(active + step, step)
    if (next < 0) return
    setActive(next)
    /* Mirrors the classic control: the highlighted row is the value, so the owner sees every step
       of the walk. Enter then merely finishes; Escape keeps the value the arrows reached. */
    choose(next, true)
  }

  const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    if (event.key === 'Tab') {
      if (open) setOpen(false)
      return
    }
    if (event.key === 'Escape') {
      if (open) {
        event.preventDefault()
        close()
      }
      return
    }
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      event.stopPropagation()
      if (!open) show()
      else move(event.key === 'ArrowDown' ? 1 : -1)
      return
    }
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      event.stopPropagation()
      if (open) close()
      else show()
      return
    }
    if ((event.key === 'Home' || event.key === 'End') && open) {
      event.preventDefault()
      setActive(event.key === 'Home' ? firstEnabled(0, 1) : firstEnabled(options.length - 1, -1))
    }
  }

  return (
    <span className={cn('cselect', disabled && 'disabled', className)}>
      <button
        ref={trigger}
        type="button"
        className="cselect-trigger"
        data-slot={dataSlot}
        aria-label={label}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        title={title || shown}
        disabled={disabled}
        onClick={() => (open ? close() : show())}
        onKeyDown={onKeyDown}
      >
        <span className="cselect-value">{shown}</span>
        <svg className="cselect-arrow" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
          <polyline points="6 9 12 15 18 9" />
        </svg>
      </button>
      {open
        ? createPortal(
            <div
              ref={menu}
              id={menuId}
              role="listbox"
              aria-label={label}
              className="cselect-menu open"
              style={{
                left: placement.left,
                top: placement.top,
                minWidth: placement.width,
                visibility: placement.ready ? 'visible' : 'hidden',
              }}
            >
              {options.map((option, index) => (
                <button
                  key={`${option.value}:${index}`}
                  type="button"
                  role="option"
                  aria-selected={option.value === value}
                  disabled={option.disabled}
                  title={option.title || option.label}
                  className={cn(
                    'cselect-option',
                    option.value === value && 'selected',
                    option.disabled && 'disabled',
                    index === active && 'active',
                  )}
                  onMouseEnter={() => !option.disabled && setActive(index)}
                  onClick={() => choose(index)}
                >
                  <span className="cselect-option-label">{option.label}</span>
                </button>
              ))}
            </div>,
            document.body,
          )
        : null}
    </span>
  )
}
