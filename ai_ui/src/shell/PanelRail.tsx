/* The rail: one icon per main panel, in the order the server composed. A disabled panel is not
 * here; the Plugins panel is where it is explained. */
import {
  ArchiveIcon,
  BookOpenIcon,
  CircleIcon,
  CodeIcon,
  FileTextIcon,
  FolderIcon,
  GitBranchIcon,
  ListTodoIcon,
  MessageSquareIcon,
  PlugIcon,
  SettingsIcon,
  SparklesIcon,
} from 'lucide-react'

import { t } from '../i18n'
import type { PanelEntry } from './boot'

const ICONS: Record<string, typeof MessageSquareIcon> = {
  chat: MessageSquareIcon,
  skills: SparklesIcon,
  plugins: PlugIcon,
  knowledge: BookOpenIcon,
  python: CodeIcon,
  artifacts: ArchiveIcon,
  viewer: FileTextIcon,
  todos: ListTodoIcon,
  git: GitBranchIcon,
  workspace: FolderIcon,
}

export function PanelRail({
  entries,
  active,
  settings,
  onOpen,
}: {
  entries: PanelEntry[]
  active: string
  settings: PanelEntry | null
  onOpen: (id: string) => void
}) {
  return (
    <nav
      data-slot="panel-rail"
      aria-label={t('ai.title')}
      className="border-border flex w-10 shrink-0 flex-col items-center gap-0.5 border-e py-1"
    >
      {entries.map((entry) => {
        const Icon = ICONS[entry.id] || CircleIcon
        return (
          <button
            key={entry.id}
            type="button"
            title={entry.title || t(entry.title_key)}
            aria-label={entry.title || t(entry.title_key)}
            aria-pressed={active === entry.id}
            className={
              'hover:bg-foreground/[0.06] rounded-md p-1.5 ' +
              (active === entry.id ? 'bg-foreground/[0.08] text-foreground' : 'text-muted-foreground')
            }
            onClick={() => onOpen(entry.id)}
          >
            <Icon className="size-4" strokeWidth={1.4} />
          </button>
        )
      })}
      <div className="flex-1" />
      {settings ? (
        <button
          type="button"
          title={settings.title || t(settings.title_key)}
          aria-label={settings.title || t(settings.title_key)}
          aria-pressed={active === settings.id}
          className={
            'hover:bg-foreground/[0.06] rounded-md p-1.5 ' +
            (active === settings.id ? 'bg-foreground/[0.08] text-foreground' : 'text-muted-foreground')
          }
          onClick={() => onOpen(settings.id)}
        >
          <SettingsIcon className="size-4" strokeWidth={1.4} />
        </button>
      ) : null}
    </nav>
  )
}
