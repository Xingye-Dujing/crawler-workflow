"use client";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";
import {
  AuiIf,
  ThreadListItemPrimitive,
  ThreadListPrimitive,
  useAui,
  useAuiState,
} from "@assistant-ui/react";
import {
  Loader2Icon,
  PlusIcon,
  SearchIcon,
} from "lucide-react";
import {
  forwardRef,
  Fragment,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ComponentPropsWithoutRef,
  type FC,
} from "react";

import { collapsedGroups, saveCollapsedGroups } from "../../../prefs";
import { useSession } from "../../../session-context";
import { groupSessions, sessionGroup, type SessionRow } from "../../../session-groups";
import { SessionsUiContext, useSessionsUi } from "../../../sessions-ui";
import { SESSION_DRAG_TYPE, SessionGroupHeader } from "../../../SessionGroupHeader";
import { ThreadListItemMore } from "./thread-list-item-more.aui";

export const ThreadList: FC = () => {
  const [search, setSearch] = useState("");
  const hasThreads = useAuiState((s) => s.threads.threadIds.length > 0);
  const session = useSession();
  // A browser can hold several accounts; each keeps its own collapsed folders.
  const account = String(session.bootstrap?.account || "default");
  const [collapsed, setCollapsed] = useState<ReadonlySet<string>>(
    () => new Set(collapsedGroups(account)),
  );
  const collapsedRef = useRef(collapsed);
  collapsedRef.current = collapsed;
  const accountRef = useRef(account);
  useEffect(() => {
    if (accountRef.current === account) return;
    accountRef.current = account;
    const next = new Set(collapsedGroups(account));
    collapsedRef.current = next;
    setCollapsed(next);
  }, [account]);
  const remember = useCallback((next: Set<string>) => {
    collapsedRef.current = next;
    setCollapsed(next);
    // Denied storage must not break the fold: the set still lives in this page.
    saveCollapsedGroups(accountRef.current, [...next]);
  }, []);
  const toggle = useCallback(
    (key: string) => {
      const next = new Set(collapsedRef.current);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      remember(next);
    },
    [remember],
  );
  const expand = useCallback(
    (key: string) => {
      if (!collapsedRef.current.has(key)) return;
      const next = new Set(collapsedRef.current);
      next.delete(key);
      remember(next);
    },
    [remember],
  );
  const ui = useMemo(() => ({ collapsed, toggle, expand }), [collapsed, expand, toggle]);

  return (
    <SessionsUiContext.Provider value={ui}>
      <ThreadListRoot>
        <ThreadListNew />
        {hasThreads && (
          <ThreadListSearch value={search} onValueChange={setSearch} />
        )}
        <ThreadListItems searchQuery={hasThreads ? search : ""} />
      </ThreadListRoot>
    </SessionsUiContext.Provider>
  );
};

export const ThreadListSearch = forwardRef<
  HTMLInputElement,
  Omit<ComponentPropsWithoutRef<typeof Input>, "value" | "onChange"> & {
    value: string;
    onValueChange: (value: string) => void;
  }
>(({ className, value, onValueChange, ...props }, ref) => {
  return (
    <div data-slot="aui_thread-list-search" className="relative px-0.5 py-1">
      <SearchIcon
        data-slot="aui_thread-list-search-icon"
        className="text-muted-foreground pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2"
      />
      <Input
        ref={ref}
        type="search"
        value={value}
        onChange={(event) => onValueChange(event.target.value)}
        onKeyDown={(event) => {
          // Escape clears the filter instead of leaving a hidden list behind.
          if (event.nativeEvent.isComposing) return
          if (event.key !== 'Escape' || !value) return
          event.preventDefault()
          onValueChange('')
        }}
        aria-label={t("ai.searchSessions")}
        placeholder={t("ai.searchSessions")}
        className={cn("h-8 ps-8 text-sm", className)}
        {...props}
      />
    </div>
  );
});

ThreadListSearch.displayName = "ThreadListSearch";

export const ThreadListRoot: FC<
  ComponentPropsWithoutRef<typeof ThreadListPrimitive.Root>
> = ({ className, ...props }) => {
  return (
    <ThreadListPrimitive.Root
      data-slot="aui_thread-list-root"
      className={cn("flex flex-col gap-0.5", className)}
      {...props}
    />
  );
};

export const ThreadListItems: FC<
  ComponentPropsWithoutRef<"div"> & { searchQuery?: string }
> = ({ className, searchQuery = "", ...props }) => {
  return (
    <div
      data-slot="aui_thread-list-items"
      className={cn("flex flex-col gap-0.5", className)}
      {...props}
    >
      <AuiIf condition={(s) => s.threads.isLoading}>
        <ThreadListSkeleton />
      </AuiIf>
      <AuiIf condition={(s) => !s.threads.isLoading}>
        <ThreadListItemGroups searchQuery={searchQuery} />
      </AuiIf>
    </div>
  );
};

/**
 * The thread list as the sidebar groups it: one entry per working folder, with the chats whose
 * folder is their own sandbox kept in one ungrouped bucket. The pure grouping lives in
 * `session-groups.ts`; this hook only maps the runtime's items onto it.
 */
export const useThreadListGroups = (searchQuery = "") => {
  const ui = useSessionsUi();
  const threadIds = useAuiState((s) => s.threads.threadIds);
  const threadItems = useAuiState((s) => s.threads.threadItems);
  const rows = useMemo<SessionRow[]>(() => {
    const itemsById = new Map(threadItems.map((item) => [item.id, item]));
    return threadIds.map((id) => {
      const item = itemsById.get(id);
      const custom = (item?.custom || {}) as {
        workspaceKind?: string;
        workspaceLabel?: string;
      };
      return {
        id,
        title: item?.title || "",
        workspaceKind: String(custom.workspaceKind || ""),
        workspaceLabel: String(custom.workspaceLabel || ""),
        lastMessageAt: item?.lastMessageAt?.getTime(),
      };
    });
  }, [threadIds, threadItems]);
  const grouped = useMemo(
    () =>
      groupSessions(rows, {
        query: searchQuery,
        collapsed: ui.collapsed,
        ungroupedLabel: t("ai.sessionGroups.ungrouped"),
      }),
    [rows, searchQuery, ui.collapsed],
  );
  return { threadIds, rows, ...grouped };
};

const ThreadListItemGroups: FC<{ searchQuery?: string }> = ({
  searchQuery = "",
}) => {
  const session = useSession();
  const { expand, toggle } = useSessionsUi();
  const { threadIds, rows, groups, flat, searching } =
    useThreadListGroups(searchQuery);
  const ungrouped = t("ai.sessionGroups.ungrouped");
  // A cloud host has no user machine: moving a chat between folders is refused by the server, so
  // the drop target and the folder's “new chat here” are not offered either.
  const cloud = Boolean(session.cloud);
  //: A folder header's badge counts the unanswered cards in its rows, plus this page's own card
  //: for the open conversation. The header never invents a count it cannot attribute.
  const pendingByConversation = useMemo(() => {
    const counts = new Map<string, number>();
    for (const row of session.otherPending || []) {
      if (!row.conversation_id) continue;
      counts.set(row.conversation_id, (counts.get(row.conversation_id) || 0) + 1);
    }
    if (session.activeId && session.pending.length) {
      counts.set(session.activeId, session.pending.length);
    }
    return counts;
  }, [session.activeId, session.otherPending, session.pending]);
  //: Opening a conversation (a click, the palette, a monitor) reveals its folder once. The id
  //: is the guard, so folding it again is not undone by the next list refresh.
  const lastActive = useRef("");
  useEffect(() => {
    const id = session.activeId;
    if (!id || lastActive.current === id) return;
    const row = rows.find((item) => item.id === id);
    if (!row) return;
    lastActive.current = id;
    expand(sessionGroup(row, ungrouped).key);
  }, [expand, rows, session.activeId, ungrouped]);
  useEffect(() => {
    if (!session.activeId) return undefined;
    // The row may mount one frame later (its group just expanded), so measure after paint.
    const frame = window.requestAnimationFrame(() => {
      const list = document.querySelector('[data-slot="aui_thread-list-items"]');
      const row = list?.querySelector(
        '[data-slot="aui_thread-list-item"][data-active]',
      );
      row?.scrollIntoView?.({ block: "nearest" });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [session.activeId]);

  const item = (index: number) => (
    <ThreadListPrimitive.ItemByIndex
      key={threadIds[index]}
      index={index}
      components={{ ThreadListItem }}
    />
  );

  if (searching && groups.length === 0) {
    return (
      <div
        data-slot="aui_thread-list-empty"
        className="text-muted-foreground px-2.5 py-4 text-sm"
      >
        {t("ai.sessionGroups.noMatch")}
      </div>
    );
  }
  if (groups.length === 0) {
    return (
      <div
        data-slot="aui_thread-list-empty"
        className="text-muted-foreground px-2.5 py-4 text-sm"
      >
        {t("ai.noSessions")}
      </div>
    );
  }
  if (flat) return groups[0].indices.map(item);

  return groups.map((group, position) => {
    const listId = `aui-session-group-${position}`;
    // The folder is named by a conversation already in it: the row is the browser's only handle
    // on the path, and the server resolves the rest.
    const anchor = threadIds[group.indices[0]] || "";
    const pending = group.indices.reduce(
      (total, index) => total + (pendingByConversation.get(rows[index]?.id || "") || 0),
      0,
    );
    const isFolder = group.kind === "folder" || group.kind === "group";
    const canDrop = isFolder && !cloud && Boolean(anchor);
    return (
      <Fragment key={group.key}>
        <SessionGroupHeader
          group={group}
          listId={listId}
          pending={pending}
          onToggle={() => toggle(group.key)}
          onNew={
            isFolder && !cloud && anchor
              ? () => {
                  expand(group.key);
                  void session.newConversationIn(anchor);
                }
              : undefined
          }
          onDropSession={
            canDrop
              ? (conversationId) => {
                  void session.moveConversationTo(conversationId, anchor);
                }
              : undefined
          }
        />
        <div id={listId} hidden={!group.expanded} className="flex flex-col gap-0.5">
          {group.expanded ? group.indices.map(item) : null}
        </div>
      </Fragment>
    );
  });
};

export const ThreadListNew = forwardRef<
  HTMLButtonElement,
  ComponentPropsWithoutRef<typeof Button> & { labelClassName?: string }
>(({ className, labelClassName, children, ...props }, ref) => {
  return (
    <ThreadListPrimitive.New asChild>
      <Button
        ref={ref}
        variant="ghost"
        data-slot="aui_thread-list-new"
        className={cn(
          "hover:bg-muted data-active:bg-muted h-8 justify-start gap-2 rounded-md px-2.5 text-sm font-normal",
          className,
        )}
        {...props}
      >
        {children ?? (
          <>
            <PlusIcon
              data-slot="aui_thread-list-new-icon"
              className="size-4 shrink-0"
            />
            <span
              data-slot="aui_thread-list-new-label"
              className={cn("whitespace-nowrap", labelClassName)}
            >
              {t("ai.newChat")}
            </span>
          </>
        )}
      </Button>
    </ThreadListPrimitive.New>
  );
});

ThreadListNew.displayName = "ThreadListNew";

const ThreadListSkeleton: FC = () => {
  return (
    <div
      role="status"
      aria-label={t("ai.sessions")}
      className="flex flex-col gap-0.5"
    >
      {Array.from({ length: 5 }, (_, i) => (
        <div
          key={i}
          aria-hidden="true"
          data-slot="aui_thread-list-skeleton-wrapper"
          className="flex h-8 items-center px-2.5"
        >
          <Skeleton
            data-slot="aui_thread-list-skeleton"
            className="h-3.5 w-full"
          />
        </div>
      ))}
    </div>
  );
};

export const ThreadListItem: FC = () => {
  const isRunning = useAuiState((s) => s.threadListItem.isRunning);
  const threadId = useAuiState((s) => s.threadListItem.id);
  const [isRenaming, setIsRenaming] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const restoreFocusRef = useRef(false);

  useEffect(() => {
    if (isRenaming || !restoreFocusRef.current) return;
    restoreFocusRef.current = false;
    triggerRef.current?.focus();
  }, [isRenaming]);

  return (
    <ThreadListItemPrimitive.Root
      data-slot="aui_thread-list-item"
      className="group hover:bg-muted focus-visible:bg-muted data-active:bg-muted has-focus-visible:bg-muted has-data-[state=open]:bg-muted relative flex h-8 items-center rounded-md transition-colors focus-visible:outline-none"
    >
      {isRenaming ? (
        <ThreadListItemRename
          onDone={(restoreFocus) => {
            restoreFocusRef.current = restoreFocus;
            setIsRenaming(false);
          }}
        />
      ) : (
        <ThreadListItemPrimitive.Trigger
          ref={triggerRef}
          data-slot="aui_thread-list-item-trigger"
          // A chat is dragged onto another folder's header; the id is the only thing it carries,
          // so the drop handler never needs a path the browser does not hold.
          draggable
          onDragStart={(event) => {
            if (!threadId) return;
            event.dataTransfer.setData(SESSION_DRAG_TYPE, threadId);
            event.dataTransfer.effectAllowed = "move";
          }}
          className="focus-visible:ring-ring/50 flex h-full min-w-0 flex-1 items-center rounded-md px-2.5 text-start text-sm outline-none group-hover:pe-9 group-has-focus-visible:pe-9 group-has-data-[state=open]:pe-9 group-data-active:pe-9 focus-visible:ring-1"
        >
          {isRunning && (
            <Loader2Icon
              aria-hidden
              data-slot="aui_thread-list-item-running"
              className="text-muted-foreground me-1.5 size-3.5 shrink-0 animate-spin"
            />
          )}
          <span
            data-slot="aui_thread-list-item-title"
            className="min-w-0 flex-1 truncate"
          >
            <ThreadListItemPrimitive.Title fallback={t("ai.noConversation")} />
          </span>
          {isRunning && <span className="sr-only">{t("ai.ui.running")}</span>}
        </ThreadListItemPrimitive.Trigger>
      )}
      <ThreadListItemMore onRename={() => setIsRenaming(true)} />
    </ThreadListItemPrimitive.Root>
  );
};

const ThreadListItemRename: FC<{
  onDone: (restoreFocus: boolean) => void;
}> = ({ onDone }) => {
  const aui = useAui();
  const title = useAuiState((s) => s.threadListItem.title) ?? "";
  const [value, setValue] = useState(title);
  const settledRef = useRef(false);
  const selectedRef = useRef(false);

  // Handlers read the input from their event because React 18 drops a `ref` passed to the function component `Input`.
  const commit = (input: HTMLInputElement | null) => {
    if (settledRef.current) return;
    settledRef.current = true;

    const next = value.trim();
    if (!next || next === title) {
      onDone(input !== null);
      return;
    }

    // Deferred so a synchronous throw lands on the rejection path too.
    Promise.resolve()
      .then(() => aui.threadListItem.rename(next))
      .then(
        () => {
          onDone(input?.matches(":focus") === true);
        },
        () => {
          settledRef.current = false;
        },
      );
  };

  const cancel = () => {
    if (settledRef.current) return;
    settledRef.current = true;
    onDone(true);
  };

  return (
    <Input
      autoFocus
      data-slot="aui_thread-list-item-rename"
      aria-label={t("ai.ui.renameThread")}
      value={value}
      className="h-7 min-w-0 flex-1 ps-2.5 pe-9 text-sm"
      onChange={(event) => setValue(event.target.value)}
      onFocus={(event) => {
        if (selectedRef.current) return;
        selectedRef.current = true;
        event.currentTarget.select();
      }}
      onBlur={() => commit(null)}
      onKeyDown={(event) => {
        if (event.nativeEvent.isComposing || event.nativeEvent.keyCode === 229)
          return;
        if (event.key === "Enter") {
          event.preventDefault();
          commit(event.currentTarget);
        } else if (event.key === "Escape") {
          event.preventDefault();
          cancel();
        }
      }}
    />
  );
};


