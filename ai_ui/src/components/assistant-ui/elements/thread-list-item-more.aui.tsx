/* A conversation row's “more” menu, including the one folder action that needs a dialog.
 *
 * The dialog is a sibling of the menu, not a child: choosing the item closes the menu, and a
 * dialog rendered inside it would unmount before it could show. */
import { useRef, useState, type FC } from "react";
import {
  ArchiveIcon,
  FileDownIcon,
  FolderInputIcon,
  MoreHorizontalIcon,
  PencilIcon,
  TrashIcon,
} from "lucide-react";
import {
  ThreadListItemMorePrimitive,
  ThreadListItemPrimitive,
  useAuiState,
} from "@assistant-ui/react";

import { exportPageUrl } from "@/api";
import { Button } from "@/components/ui/button";
import { t } from "@/i18n";

import { SessionFolderDialog } from "../../../SessionFolderDialog";
import { useSession } from "../../../session-context";
import { sessionGroup } from "../../../session-groups";
import { useSessionsUi } from "../../../sessions-ui";

export const ThreadListItemMore: FC<{ onRename: () => void }> = ({ onRename }) => {
  const threadId = useAuiState((s) => s.threadListItem.id);
  const running = useAuiState((s) => s.threadListItem.isRunning);
  const session = useSession();
  const ui = useSessionsUi();
  const [moving, setMoving] = useState(false);
  const triggerRef = useRef<HTMLButtonElement>(null);
  // A cloud host has no user machine, so the folder action is not even offered; the server
  // would refuse it by name.
  const cloud = Boolean(session.cloud);  return (
    <>
      <ThreadListItemMorePrimitive.Root sharedFocusGroup>
        <ThreadListItemMorePrimitive.Trigger asChild>
          <Button
            ref={triggerRef}
            variant="ghost"
            size="icon"
            data-slot="aui_thread-list-item-more"
            className="data-[state=open]:bg-accent absolute end-1.5 top-1/2 size-6 -translate-y-1/2 p-0 opacity-0 group-hover:opacity-100 group-has-focus-visible:opacity-100 group-data-active:opacity-100 data-[state=open]:opacity-100"
          >
            <MoreHorizontalIcon className="size-3.5" />
            <span className="sr-only">{t("ai.ui.moreOptions")}</span>
          </Button>
        </ThreadListItemMorePrimitive.Trigger>
        <ThreadListItemMorePrimitive.Content
          side="right"
          align="start"
          sideOffset={6}
          data-slot="aui_thread-list-item-more-content"
          className="bg-popover text-popover-foreground data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95 data-[state=open]:animate-in data-[state=closed]:fade-out-0 data-[state=closed]:zoom-out-95 data-[state=closed]:animate-out data-[side=bottom]:slide-in-from-top-2 data-[side=left]:slide-in-from-right-2 data-[side=right]:slide-in-from-left-2 data-[side=top]:slide-in-from-bottom-2 z-50 min-w-32 overflow-hidden rounded-xl border p-1.5"
        >
          <ThreadListItemMorePrimitive.Item
            data-slot="aui_thread-list-item-more-item"
            className="hover:bg-accent hover:text-accent-foreground focus:bg-accent focus:text-accent-foreground flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-sm outline-none select-none"
            onSelect={onRename}
          >
            <PencilIcon className="size-4" />
            {t("ai.ui.rename")}
          </ThreadListItemMorePrimitive.Item>
          {cloud ? null : (
            <ThreadListItemMorePrimitive.Item
              data-slot="aui_thread-list-item-more-item"
              data-action="move-workspace"
              className="hover:bg-accent hover:text-accent-foreground focus:bg-accent focus:text-accent-foreground flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-sm outline-none select-none"
              onSelect={() => setMoving(true)}
            >
              <FolderInputIcon className="size-4" />
              {t("ai.sessionGroups.moveTo")}
            </ThreadListItemMorePrimitive.Item>
          )}
          <ThreadListItemMorePrimitive.Item
            data-slot="aui_thread-list-item-more-item"
            data-action="export-page"
            className="hover:bg-accent hover:text-accent-foreground focus:bg-accent focus:text-accent-foreground flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-sm outline-none select-none"
            onSelect={() => {
              if (threadId) window.open(exportPageUrl(threadId), "_blank", "noopener");
            }}
          >
            <FileDownIcon className="size-4" />
            {t("ai.exportPage")}
          </ThreadListItemMorePrimitive.Item>
          <ThreadListItemPrimitive.Archive asChild>
            <ThreadListItemMorePrimitive.Item
              data-slot="aui_thread-list-item-more-item"
              className="hover:bg-accent hover:text-accent-foreground focus:bg-accent focus:text-accent-foreground flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-sm outline-none select-none"
            >
              <ArchiveIcon className="size-4" />
              {t("ai.archived")}
            </ThreadListItemMorePrimitive.Item>
          </ThreadListItemPrimitive.Archive>
          <ThreadListItemPrimitive.Delete asChild>
            <ThreadListItemMorePrimitive.Item
              data-slot="aui_thread-list-item-more-item"
              className="text-destructive hover:bg-destructive/10 hover:text-destructive focus:bg-destructive/10 focus:text-destructive flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-sm outline-none select-none"
            >
              <TrashIcon className="size-4" />
              {t("ai.delete")}
            </ThreadListItemMorePrimitive.Item>
          </ThreadListItemPrimitive.Delete>
        </ThreadListItemMorePrimitive.Content>
      </ThreadListItemMorePrimitive.Root>
      {moving ? (
        <SessionFolderDialog
          open={moving}
          conversationId={threadId}
          title={t("ai.sessionGroups.moveTitle")}
          description={running ? t("ai.sessionGroups.running") : t("ai.sessionGroups.moveHint")}
          onClose={() => {
            setMoving(false);
            // The menu item that opened it is gone with the menu: put the keyboard back on the
            // row's own trigger instead of <body>.
            triggerRef.current?.focus();
          }}
          onSaved={({ conversation }) => {
            if (!conversation) return;
            // The row answered its own new folder: move it now and reveal its group, without
            // waiting for a list refresh that may fail.
            session.mergeConversation(conversation);
            ui.expand(
              sessionGroup(
                {
                  id: conversation.id,
                  title: conversation.title || "",
                  workspaceKind: conversation.workspace_kind,
                  workspaceLabel: conversation.workspace_label,
                },
                t("ai.sessionGroups.ungrouped"),
              ).key,
            );
          }}
        />
      ) : null}
    </>
  );
};
