/* The user's own todo list.
 *
 * It is NOT the assistant's plan: a plan is this turn's steps, a todo survives the conversation.
 * The panel only uses the action door (`todo.list/add/update/complete/delete`), so a disabled
 * Todos panel withdraws the same capability from the assistant. */
import { useCallback, useEffect, useState } from 'react'

import { t } from '../../i18n'
import { callPanel } from '../../shell/actions'
import type { PanelProps } from '../../shell/types'
import { CheckIcon, PlusIcon, TrashIcon } from 'lucide-react'

type Todo = {
  id: string
  title: string
  notes_md?: string
  status: string
  due_date?: string
  origin?: string
  list_id?: string
}

export default function TodosPanel(_props: PanelProps) {
  const [rows, setRows] = useState<Todo[]>([])
  const [filter, setFilter] = useState<'open' | 'all'>('open')
  const [draft, setDraft] = useState('')
  const [due, setDue] = useState('')
  const [error, setError] = useState('')
  const [editing, setEditing] = useState<{ id: string; title: string } | null>(null)
  const [deleting, setDeleting] = useState('')

  const load = useCallback(async () => {
    const answer = await callPanel<{ todos: Todo[] }>('todos', 'todo.list', {
      status: filter === 'open' ? 'open' : '',
      limit: 200,
    })
    setRows(answer.todos || [])
  }, [filter])

  const run = useCallback(
    async (work: () => Promise<unknown>) => {
      setError('')
      try {
        await work()
        await load()
      } catch (failure) {
        setError((failure as Error).message)
      }
    },
    [load],
  )

  useEffect(() => {
    void run(async () => undefined)
  }, [run])

  const add = () => {
    const title = draft.trim()
    if (!title) return
    void run(async () => {
      await callPanel('todos', 'todo.add', { title, due_date: due, origin: 'user' })
      setDraft('')
      setDue('')
    })
  }

  const toggle = (row: Todo) =>
    void run(() => callPanel('todos', 'todo.complete', { todo_id: row.id, done: row.status !== 'done' }))

  const saveTitle = (row: Todo, title: string) => {
    setEditing(null)
    const next = title.trim()
    if (!next || next === row.title) return
    void run(() => callPanel('todos', 'todo.update', { todo_id: row.id, title: next }))
  }

  const remove = (id: string) =>
    void run(async () => {
      await callPanel('todos', 'todo.delete', { todo_id: id }, true)
      setDeleting('')
    })

  return (
    <div data-slot="panel-todos" className="flex h-full min-h-0 flex-col">
      <div className="border-border flex shrink-0 items-center gap-1 border-b px-2 py-1.5">
        {(['open', 'all'] as const).map((value) => (
          <button
            key={value}
            type="button"
            className={
              'rounded-sm px-2 py-1 text-[12px] ' +
              (filter === value
                ? 'bg-foreground/[0.06] text-foreground'
                : 'text-muted-foreground hover:text-foreground')
            }
            aria-pressed={filter === value}
            onClick={() => setFilter(value)}
          >
            {t(value === 'open' ? 'panel.todos.open' : 'panel.todos.all')}
          </button>
        ))}
        <span className="text-muted-foreground ms-auto text-[10px]">{rows.length}</span>
      </div>

      <div className="border-border flex shrink-0 flex-wrap items-center gap-1.5 border-b px-2 py-1.5">
        <input
          className="border-border bg-background min-w-0 flex-1 rounded-sm border px-2 py-1 text-[12px] outline-none focus:border-foreground/40"
          placeholder={t('panel.todos.placeholder')}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Enter') add()
          }}
        />
        <input
          type="date"
          aria-label={t('panel.todos.due')}
          className="border-border bg-background text-muted-foreground rounded-sm border px-1.5 py-1 text-[11px] outline-none"
          value={due}
          onChange={(event) => setDue(event.target.value)}
        />
        <button
          type="button"
          className="border-foreground text-foreground hover:bg-foreground/[0.06] inline-flex items-center gap-1 rounded-sm border px-2 py-1 text-[11px]"
          onClick={add}
        >
          <PlusIcon className="size-3" />
          {t('panel.todos.add')}
        </button>
      </div>

      {error ? <p className="text-destructive px-3 py-1.5 text-[11px]">{error}</p> : null}

      <div className="min-h-0 flex-1 overflow-y-auto p-1">
        {rows.length === 0 ? (
          <p className="text-muted-foreground p-3 text-[12px]">{t('panel.todos.empty')}</p>
        ) : (
          rows.map((row) => {
            const done = row.status === 'done'
            return (
              <div
                key={row.id}
                className="hover:bg-foreground/[0.04] group flex items-center gap-2 rounded-sm px-2 py-1"
              >
                <button
                  type="button"
                  aria-label={t('panel.todos.done')}
                  aria-pressed={done}
                  className={
                    'flex size-4 shrink-0 items-center justify-center rounded-full border ' +
                    (done ? 'border-foreground/40 text-muted-foreground' : 'border-border text-transparent')
                  }
                  onClick={() => toggle(row)}
                >
                  <CheckIcon className="size-3" />
                </button>
                {editing?.id === row.id ? (
                  <input
                    autoFocus
                    className="border-border bg-background min-w-0 flex-1 rounded-sm border px-1.5 py-0.5 text-[12px] outline-none"
                    value={editing.title}
                    onChange={(event) => setEditing({ id: row.id, title: event.target.value })}
                    onBlur={() => saveTitle(row, editing.title)}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter') saveTitle(row, editing.title)
                      if (event.key === 'Escape') setEditing(null)
                    }}
                  />
                ) : (
                  <button
                    type="button"
                    className={
                      'min-w-0 flex-1 truncate text-start text-[12.5px] ' +
                      (done ? 'text-muted-foreground line-through' : '')
                    }
                    onClick={() => setEditing({ id: row.id, title: row.title })}
                  >
                    {row.title}
                  </button>
                )}
                {row.origin === 'plan' || row.origin === 'ai' ? (
                  <span className="text-muted-foreground shrink-0 text-[9px] uppercase tracking-wide">
                    {t(`panel.todos.origin.${row.origin}`)}
                  </span>
                ) : null}
                {row.due_date ? (
                  <span className="text-muted-foreground shrink-0 font-mono text-[10px]">{row.due_date}</span>
                ) : null}
                {deleting === row.id ? (
                  <span className="flex shrink-0 items-center gap-1">
                    <span className="text-destructive text-[10px]">{t('panel.todos.confirmDelete')}</span>
                    <button
                      type="button"
                      className="text-destructive text-[10px] underline"
                      onClick={() => remove(row.id)}
                    >
                      {t('panel.todos.delete')}
                    </button>
                    <button
                      type="button"
                      className="text-muted-foreground text-[10px]"
                      onClick={() => setDeleting('')}
                    >
                      {t('panel.todos.cancel')}
                    </button>
                  </span>
                ) : (
                  <button
                    type="button"
                    aria-label={t('panel.todos.delete')}
                    className="text-muted-foreground hover:text-destructive shrink-0 opacity-0 group-hover:opacity-100"
                    onClick={() => setDeleting(row.id)}
                  >
                    <TrashIcon className="size-3.5" />
                  </button>
                )}
              </div>
            )
          })
        )}
      </div>
    </div>
  )
}
