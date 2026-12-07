/* The repository as a panel.
 *
 * Reads are `git.status/diff/log/branches`; every write is two steps: ask the server for the exact
 * argv (`git.plan`), show it, and only then run the same action through the panel door. There is
 * no client-side command string: the line the user confirms is the list the server executes.
 */
import { useCallback, useEffect, useState } from 'react'
import { GitBranchIcon, RefreshCwIcon } from 'lucide-react'

import { OmmSelect } from '../../components/OmmSelect'
import { t } from '../../i18n'
import { callPanel } from '../../shell/actions'
import type { PanelProps } from '../../shell/types'

type Branch = { name: string; upstream: string; ahead: number; behind: number }
type Change = { path: string; index: string; worktree: string; staged: boolean; untracked: boolean }
type Commit = { commit: string; subject: string }
type Repo = { root: string; branch: Branch; changes: Change[]; clean: boolean; branches: string[]; log: Commit[] }
type Answer = { ok: boolean; command: string[]; stdout: string; stderr: string; exit_code: number }
type Pending = { action: string; args: Record<string, unknown>; command: string[] }

const input =
  'border-border bg-background rounded-sm border px-2 py-1 text-[12px] outline-none focus:border-foreground/40'
const small = 'border-border text-muted-foreground hover:text-foreground rounded-sm border px-2 py-0.5 text-[11px]'

/* The actions a panel click may ask the server to preview; the ids match services.git.WRITE_ACTIONS. */
const APPROVAL = new Set(['push', 'discard', 'amend'])

export default function GitPanel({ session }: PanelProps) {
  const initialRoot = String(session.bootstrap?.workspace?.folder || '')
  const [root, setRoot] = useState(initialRoot)
  const [rootDraft, setRootDraft] = useState(initialRoot)
  const [repo, setRepo] = useState<Repo | null>(null)
  const [selected, setSelected] = useState<{ path: string; staged: boolean } | null>(null)
  const [diffText, setDiffText] = useState('')
  const [message, setMessage] = useState('')
  const [branchName, setBranchName] = useState('')
  const [pending, setPending] = useState<Pending | null>(null)
  const [status, setStatus] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setError('')
    try {
      const answer = await callPanel<Repo>('git', 'git.status', { root })
      setRepo(answer)
    } catch (failure) {
      setRepo(null)
      setError((failure as Error).message)
    }
  }, [root])

  useEffect(() => {
    void load()
  }, [load])

  /* The root is a committed value, not a keystroke: the panel used to run `git status` for every
     character typed into this box. Enter, blur or the refresh button asks; editing alone does not. */
  const commitRoot = useCallback(() => {
    const next = rootDraft.trim()
    if (next === root) {
      void load()
      return
    }
    setRoot(next)
  }, [load, root, rootDraft])

  const openDiff = async (path: string, staged: boolean) => {
    setError('')
    setSelected({ path, staged })
    try {
      const answer = await callPanel<{ diff: string }>('git', 'git.diff', { root: repo?.root || root, path, staged })
      setDiffText(answer.diff || '')
    } catch (failure) {
      setDiffText('')
      setError((failure as Error).message)
    }
  }

  const preview = async (action: string, args: Record<string, unknown>) => {
    setError('')
    setStatus('')
    try {
      const answer = await callPanel<{ command: string[] }>('git', 'git.plan', { root: repo?.root || root, action, ...args })
      setPending({ action, args, command: answer.command })
    } catch (failure) {
      setPending(null)
      setError((failure as Error).message)
    }
  }

  const execute = async () => {
    if (!pending) return
    setError('')
    try {
      const answer = await callPanel<Answer>(
        'git',
        `git.${pending.action}`,
        { root: repo?.root || root, ...pending.args },
        APPROVAL.has(pending.action),
      )
      setStatus((answer.stdout || answer.stderr || t('panel.git.done')).trim().slice(0, 2000))
      setPending(null)
      setDiffText('')
      setSelected(null)
      await load()
    } catch (failure) {
      setError((failure as Error).message)
    }
  }

  const branch = repo?.branch
  return (
    <div data-slot="panel-git" className="flex h-full min-h-0 flex-col">
      <div className="border-border flex shrink-0 items-center gap-1.5 border-b px-2 py-1.5">
        <input
          className={input + ' min-w-0 flex-1'}
          placeholder={t('panel.git.root')}
          value={rootDraft}
          onChange={(event) => setRootDraft(event.target.value)}
          onBlur={commitRoot}
          onKeyDown={(event) => {
            if (event.key === 'Enter') commitRoot()
          }}
        />
        <button type="button" className={small} aria-label={t('panel.git.refresh')} onClick={commitRoot}>
          <RefreshCwIcon className="size-3" />
        </button>
      </div>

      {repo ? (
        <div className="border-border flex flex-wrap items-center gap-1.5 border-b px-2 py-1.5 text-[12px]">
          <GitBranchIcon className="text-muted-foreground size-3.5" />
          <span className="font-medium">{branch?.name || '?'}</span>
          {branch?.upstream ? (
            <span className="text-muted-foreground text-[10px]">
              {branch.upstream} · ↑{branch.ahead} ↓{branch.behind}
            </span>
          ) : null}
          <OmmSelect
            className={input + ' ms-auto max-w-40'}
            value={branch?.name || ''}
            options={[
              ...(!(repo.branches || []).includes(branch?.name || '') && branch?.name
                ? [{ value: branch.name, label: branch.name }]
                : []),
              ...(repo.branches || []).map((name) => ({ value: name, label: name })),
            ]}
            onChange={(name) => {
              if (!name || name === branch?.name) return
              void preview('checkout', { branch: name })
            }}
          />
          <input
            className={input + ' w-28'}
            placeholder={t('panel.git.newBranch')}
            value={branchName}
            onChange={(event) => setBranchName(event.target.value)}
          />
          <button
            type="button"
            className={small}
            disabled={!branchName.trim()}
            onClick={() => void preview('branch_create', { branch: branchName.trim() })}
          >
            {t('panel.git.createBranch')}
          </button>
        </div>
      ) : null}

      {error ? <p className="text-destructive px-3 py-1.5 text-[11px]">{error}</p> : null}
      {status ? (
        <pre className="border-border text-muted-foreground max-h-24 overflow-auto border-b px-3 py-1.5 font-mono text-[10px]">
          {status}
        </pre>
      ) : null}

      {repo ? (
        <div className="flex min-h-0 flex-1">
          <section className="border-border flex w-64 shrink-0 flex-col border-e">
            <div className="min-h-0 flex-1 overflow-y-auto p-1">
              {repo.changes.length === 0 ? (
                <p className="text-muted-foreground p-2 text-[11px]">{t('panel.git.noChanges')}</p>
              ) : (
                repo.changes.map((row) => (
                  <div
                    key={row.path}
                    className={
                      'group flex items-center gap-1 rounded-sm px-1.5 py-0.5 ' +
                      (selected?.path === row.path ? 'bg-foreground/[0.06]' : 'hover:bg-foreground/[0.04]')
                    }
                  >
                    <button
                      type="button"
                      className="min-w-0 flex-1 truncate text-start text-[11.5px]"
                      title={row.path}
                      onClick={() => void openDiff(row.path, row.staged)}
                    >
                      {row.path}
                    </button>
                    <span className="text-muted-foreground shrink-0 font-mono text-[9px]">
                      {row.index}
                      {row.worktree}
                    </span>
                    <button
                      type="button"
                      className="text-muted-foreground hover:text-foreground shrink-0 text-[9px]"
                      onClick={() =>
                        void preview(row.staged ? 'unstage' : 'stage', { paths: [row.path] })
                      }
                    >
                      {row.staged ? t('panel.git.unstage') : t('panel.git.stage')}
                    </button>
                    {!row.untracked ? (
                      <button
                        type="button"
                        className="text-muted-foreground hover:text-destructive shrink-0 text-[9px] opacity-0 group-hover:opacity-100"
                        onClick={() => void preview('discard', { paths: [row.path] })}
                      >
                        {t('panel.git.discard')}
                      </button>
                    ) : null}
                  </div>
                ))
              )}
            </div>
            <div className="border-border flex flex-col gap-1 border-t p-1.5">
              <textarea
                className={input + ' min-h-16 resize-y'}
                placeholder={t('panel.git.commitMessage')}
                value={message}
                onChange={(event) => setMessage(event.target.value)}
              />
              <button
                type="button"
                className={small}
                disabled={!message.trim()}
                onClick={() => void preview('commit', { message: message.trim() })}
              >
                {t('panel.git.commit')}
              </button>
            </div>
          </section>

          <section className="flex min-w-0 flex-1 flex-col">
            <div className="border-border flex flex-wrap items-center gap-1 border-b px-2 py-1">
              <button type="button" className={small} onClick={() => void preview('pull', {})}>
                {t('panel.git.pull')}
              </button>
              <button type="button" className={small} onClick={() => void preview('push', {})}>
                {t('panel.git.push')}
              </button>
              <button type="button" className={small} onClick={() => void preview('stash', {})}>
                {t('panel.git.stash')}
              </button>
              <button type="button" className={small} onClick={() => void preview('init', {})}>
                {t('panel.git.init')}
              </button>
            </div>
            <div className="min-h-0 flex-1 overflow-auto">
              {diffText ? (
                <pre className="whitespace-pre-wrap break-words p-3 font-mono text-[11px] leading-5">{diffText}</pre>
              ) : (
                <p className="text-muted-foreground p-3 text-[11px]">{t('panel.git.emptyDiff')}</p>
              )}
            </div>
            <div className="border-border max-h-32 shrink-0 overflow-y-auto border-t p-1.5">
              {(repo.log || []).map((row) => (
                <div key={row.commit} className="flex gap-2 px-1 text-[11px]">
                  <span className="text-muted-foreground shrink-0 font-mono">{row.commit}</span>
                  <span className="truncate">{row.subject}</span>
                </div>
              ))}
            </div>
          </section>
        </div>
      ) : null}

      {pending ? (
        <div className="border-border bg-card flex shrink-0 flex-wrap items-center gap-2 border-t px-2 py-1.5">
          <span className="text-muted-foreground text-[10px] uppercase tracking-wide">{t('panel.git.willRun')}</span>
          <code className="min-w-0 flex-1 truncate font-mono text-[11px]">{pending.command.join(' ')}</code>
          <button type="button" className={small} onClick={() => void execute()}>
            {t('panel.git.execute')}
          </button>
          <button
            type="button"
            className="text-muted-foreground text-[11px]"
            onClick={() => setPending(null)}
          >
            {t('panel.git.cancel')}
          </button>
        </div>
      ) : null}
    </div>
  )
}
