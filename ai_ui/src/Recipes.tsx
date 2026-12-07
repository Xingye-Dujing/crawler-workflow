/* The live recipe run, above the composer. The server owns the run and its evidence; this strip
 * only says which step is current and lets the user skip one (the choice is recorded as evidence). */
import { useCallback, useEffect, useState } from 'react'

import { json, post } from './api'
import { useShell } from './DockFrame'
import { t } from './i18n'
import type { Session } from './useAiSession'

type RecipeStep = { id: string; title: string; tool?: string; status: string }

type RecipeRun = {
  run_id: string
  recipe_id: string
  title: string
  status: string
  step_index: number
  current?: { id?: string; title?: string }
  steps: RecipeStep[]
}

export function RecipeStrip({ session }: { session: Session }) {
  const { visible } = useShell()
  const [recipe, setRecipe] = useState<RecipeRun | null>(null)

  const load = useCallback(async () => {
    if (!session.activeId) {
      setRecipe(null)
      return
    }
    try {
      const payload = await json<{ active?: RecipeRun }>(
        `/recipes?conversation_id=${encodeURIComponent(session.activeId)}`,
      )
      setRecipe(payload.active || null)
    } catch {
      // the strip is informational; the next turn or poll re-reads it
    }
  }, [session.activeId])

  useEffect(() => {
    if (!visible) return undefined
    void load()
    const timer = window.setInterval(() => void load(), 5000)
    return () => window.clearInterval(timer)
  }, [load, visible])

  if (!recipe || recipe.status !== 'running') return null

  const skip = async () => {
    try {
      await post('/recipes/skip', { conversation_id: session.activeId })
    } catch {
      // the next poll shows the server's own state
    }
    await load()
  }

  const total = recipe.steps.length
  const index = Math.min(total, (Number(recipe.step_index) || 0) + 1)

  return (
    <div
      data-slot="recipe-strip"
      className="border-border bg-card aui-enter-soft flex flex-col gap-1 rounded-sm border px-2 py-1.5"
    >
      <div className="flex items-center gap-2 text-[11px]">
        <span className="font-medium">{recipe.title}</span>
        <span className="text-muted-foreground">{t('ai.recipe.progress', { index, total })}</span>
        <button
          type="button"
          className="border-border hover:bg-foreground/[0.06] aui-press ms-auto rounded-sm border px-2 py-0.5"
          onClick={() => void skip()}
        >
          {t('ai.recipe.skip')}
        </button>
      </div>
      <div className="aui-stagger flex flex-wrap gap-1">
        {recipe.steps.map((step, position) => {
          const status = String(step.status || 'pending')
          const tone =
            status === 'done'
              ? 'border-border text-muted-foreground'
              : status === 'current'
                ? 'border-foreground/30 text-foreground'
                : status === 'failed'
                  ? 'border-destructive/40 text-destructive'
                  : status === 'skipped'
                    ? 'border-border text-muted-foreground line-through'
                    : 'border-border text-muted-foreground'
          const marker =
            status === 'done' ? '✓' : status === 'skipped' ? '↷' : status === 'current' ? '●' : String(position + 1)
          return (
            <span
              key={step.id}
              title={step.tool || ''}
              className={`inline-flex items-center gap-1 rounded-sm border px-1.5 py-0.5 text-[10px] ${tone}`}
            >
              {marker} {step.title}
            </span>
          )
        })}
      </div>
    </div>
  )
}
