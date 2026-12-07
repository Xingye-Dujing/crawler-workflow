"use client";

import {
  ComposerAddAttachment,
  ComposerAttachments,
  UserMessageAttachments,
} from "@/components/assistant-ui/elements/attachment.aui";
import { File, getFileHref } from "@/components/assistant-ui/elements/file";
import { ThreadFollowupSuggestions } from "@/components/assistant-ui/elements/follow-up-suggestions.aui";
import { Image as MessageImage } from "@/components/assistant-ui/elements/image";
import { MarkdownText } from "@/components/assistant-ui/elements/markdown-text";
import {
  Reasoning,
  ReasoningContent,
  ReasoningRoot,
  ReasoningText,
  ReasoningTrigger,
} from "@/components/assistant-ui/elements/reasoning.aui";
import { ThinkingIndicator } from "@/components/assistant-ui/elements/thinking-indicator";
import { ToolFallback } from "@/components/assistant-ui/elements/tool-fallback.aui";
import {
  ToolGroupContent,
  ToolGroupRoot,
  ToolGroupTrigger,
} from "@/components/assistant-ui/elements/tool-group.aui";
import { TooltipIconButton } from "@/components/assistant-ui/elements/tooltip-icon-button";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";
import { t } from "@/i18n";
import { useSession } from "@/session-context";
import { ActivityLine } from "@/ActivityStatus";
import type { Item, Question } from "@/model";
import { formatTokenCount } from "@/components/assistant-ui/utils/tokens";
import {
  ActionBarMorePrimitive,
  ActionBarPrimitive,
  AuiIf,
  type AssistantState,
  BranchPickerPrimitive,
  ComposerPrimitive,
  ErrorPrimitive,
  groupPartByType,
  MessagePrimitive,
  SuggestionPrimitive,
  ThreadPrimitive,
  type FileMessagePartComponent,
  type ImageMessagePartComponent,
  type TextMessagePartComponent,
  type ToolCallMessagePartComponent,
  useAui,
  useAuiState,
} from "@assistant-ui/react";
import {
  ArrowDownIcon,
  ArrowUpIcon,
  AudioLinesIcon,
  CheckIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  CopyIcon,
  CornerDownLeftIcon,
  DownloadIcon,
  MicIcon,
  MoreHorizontalIcon,
  PhoneIcon,
  RefreshCwIcon,
  TriangleAlertIcon,
  XIcon,
  Loader2Icon,
  SquareIcon,
  PlayIcon,
  ThumbsDownIcon,
  ThumbsUpIcon,
} from "lucide-react";
import {
  createContext,
  useContext,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ComponentType,
  type FC,
  type PropsWithChildren,
} from "react";

export type ThreadGroupPart = MessagePrimitive.GroupedParts.GroupPart;

const DefaultToolGroup: FC<PropsWithChildren<{ group: ThreadGroupPart }>> = ({
  group,
  children,
}) => {
  const [open, setOpen] = useState(false);

  return (
    <ToolGroupRoot
      variant="ghost"
      open={open || group.counts.requiresAction > 0}
      onOpenChange={setOpen}
    >
      <ToolGroupTrigger
        count={group.indices.length}
        active={group.status.type === "running"}
      />
      <ToolGroupContent>{children}</ToolGroupContent>
    </ToolGroupRoot>
  );
};

const shouldShowComposerResume = (s: AssistantState) =>
  !!s.thread.canResume && s.composer.type === "thread" && s.composer.isEmpty;

const reasoningDuration = (timing: ThreadGroupPart["timing"]) =>
  timing?.completedAt === undefined
    ? undefined
    : Math.round((timing.completedAt - timing.startedAt) / 1000);

/**
 * Optional component overrides for the thread. `AssistantMessage` and
 * `Welcome` replace whole sections; the message slots override tool calls,
 * part groups, and the pending indicator. Tool UIs registered
 * by name (toolkit `render`, `useAssistantDataUI`) take precedence over
 * `ToolFallback`. When `TaskGroup` is set, tool calls that carry a nested
 * conversation and have no registered UI render through it instead of the
 * tool group; without it they render like any other tool call.
 * `ComposerExtra` renders in the composer's action row beside the attach
 * button.
 */
export type ThreadComponents = {
  AssistantMessage?: ComponentType | undefined;
  Welcome?: ComponentType | undefined;
  Indicator?: ComponentType | undefined;
  ToolFallback?: ToolCallMessagePartComponent | undefined;
  ToolGroup?:
    | ComponentType<PropsWithChildren<{ group: ThreadGroupPart }>>
    | undefined;
  ReasoningGroup?:
    | ComponentType<PropsWithChildren<{ group: ThreadGroupPart }>>
    | undefined;
  TaskGroup?: ComponentType<{ group: ThreadGroupPart }> | undefined;
  ComposerExtra?: ComponentType | undefined;
  /** A full-width bar above the input: the panel's provider/model/skill/context controls. */
  ComposerBar?: ComponentType | undefined;
};

const messageGroupBy = groupPartByType({
  reasoning: ["group-chainOfThought", "group-reasoning"],
  "tool-call": ["group-chainOfThought", "group-tool"],
  "standalone-tool-call": [],
});

type ThreadGroupKey =
  | "group-chainOfThought"
  | "group-reasoning"
  | "group-tool"
  | "group-task";

const TASK_GROUP_PATH: readonly ThreadGroupKey[] = [
  "group-chainOfThought",
  "group-task",
];

const taskAwareGroupBy = (
  part: Parameters<typeof messageGroupBy>[0],
  context?: Parameters<typeof messageGroupBy>[1],
): readonly ThreadGroupKey[] => {
  const path = messageGroupBy(part, context);
  return part.type === "tool-call" &&
    part.messages !== undefined &&
    path.length > 0 &&
    !context?.toolUIs?.[part.toolName]?.length
    ? TASK_GROUP_PATH
    : path;
};

export type ThreadProps = {
  components?: ThreadComponents | undefined;
  autoFocus?: boolean | undefined;
};

const EMPTY_COMPONENTS: ThreadComponents = {};

const ThreadComponentsContext =
  createContext<ThreadComponents>(EMPTY_COMPONENTS);

// Startup exposes a loading placeholder thread; treat it as a new chat so
// the composer mounts centered. Loads after startup keep the docked layout.
const isNewChatView = (s: AssistantState) =>
  s.thread.messages.length === 0 &&
  (!s.thread.isLoading || s.threads.isLoading);

// A switched thread that is still fetching its history: skeleton, not welcome.
const isHistoryLoadingView = (s: AssistantState) =>
  s.thread.messages.length === 0 &&
  s.thread.isLoading &&
  !s.thread.isDisabled &&
  !s.threads.isLoading;

const ThreadHistorySkeleton: FC = () => (
  <div
    data-slot="aui_thread-history-skeleton"
    role="status"
    className="animate-in fade-in fill-mode-both flex flex-col gap-y-6 [animation-delay:150ms] [animation-duration:200ms]"
  >
    <span className="sr-only">{t("ai.ui.loadingConversation")}</span>
    <Skeleton className="ml-auto h-9 w-2/5 rounded-xl motion-reduce:animate-none" />
    <div className="flex flex-col gap-y-2">
      <Skeleton className="h-4 w-11/12 motion-reduce:animate-none" />
      <Skeleton className="h-4 w-4/5 motion-reduce:animate-none" />
      <Skeleton className="h-4 w-3/5 motion-reduce:animate-none" />
    </div>
    <Skeleton className="ml-auto h-9 w-1/3 rounded-xl motion-reduce:animate-none" />
    <div className="flex flex-col gap-y-2">
      <Skeleton className="h-4 w-10/12 motion-reduce:animate-none" />
      <Skeleton className="h-4 w-2/3 motion-reduce:animate-none" />
    </div>
  </div>
);

const isApprovalQuestion = (question: Question): boolean =>
  String(question.kind || "") === "approval" ||
  (question.options || []).some(
    (option) => typeof option !== "string" && option.value === "approve",
  );

const optionValue = (option: NonNullable<Question["options"]>[number]): string =>
  typeof option === "string" ? option : String(option.value ?? option.label);

const optionLabel = (option: NonNullable<Question["options"]>[number]): string =>
  typeof option === "string" ? option : option.label;

/**
 * The decision tray: the card stays in the transcript as the durable record, but the choice is
 * also placed where the hands are — above the composer. It never steals focus from someone who is
 * already typing; it just waits with a number key for everyone else.
 */
const PendingDecisionTray: FC = () => {
  const session = useSession();
  const decision = session.pending[0];
  const first = decision?.questions[0];
  const [hidden, setHidden] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const firstButton = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    setHidden(false);
    const active = document.activeElement as HTMLElement | null;
    const typing = active?.closest(
      ".aui-composer-root, textarea, input, [contenteditable='true']",
    );
    if (!typing) firstButton.current?.focus({ preventScroll: true });
  }, [decision?.callId]);

  if (!decision || !first || hidden) return null;
  const approval = isApprovalQuestion(first);
  const options = (first.options || []).slice(0, 8);
  if (approval && !options.length) {
    options.push({ label: t("ai.ui.allow"), value: "approve" });
  }
  const choose = (value: string) => {
    if (approval) {
      session.answer({ callId: decision.callId, approved: value === "approve" });
      return;
    }
    session.answer({
      callId: decision.callId,
      answers: { [first.id]: { optionIds: [value] } },
    });
  };
  return (
    <div
      ref={rootRef}
      data-slot="aui-decision-tray"
      role="region"
      aria-label={t("ai.questionTray")}
      tabIndex={-1}
      className="aui-enter-soft border-border bg-card flex flex-col gap-1.5 rounded-md border p-2.5 shadow-(--shadow)"
      onKeyDown={(event) => {
        if (event.key === "Escape") {
          setHidden(true);
          return;
        }
        const index = Number(event.key) - 1;
        const button = event.currentTarget.querySelectorAll<HTMLButtonElement>(
          "[data-tray-option]",
        )[index];
        if (Number.isInteger(index) && index >= 0 && button) {
          event.preventDefault();
          button.click();
        }
      }}
    >
      <div className="flex items-baseline gap-2">
        <span className="text-muted-foreground font-mono text-[10px] uppercase tracking-wide">
          {approval ? t("ai.approvalNeeded") : t("ai.questionTray")}
        </span>
        <p className="min-w-0 flex-1 truncate text-[12.5px]">
          {first.question || first.header || t("ai.questionTray")}
        </p>
        <button
          type="button"
          className="text-muted-foreground hover:text-foreground shrink-0 border-0 bg-transparent text-[11px]"
          aria-label={t("ai.close")}
          onClick={() => setHidden(true)}
        >
          <XIcon className="size-3.5" />
        </button>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        {options.map((option, index) => {
          const value = optionValue(option);
          const deny = value === "deny" || value === "reject";
          return (
            <button
              key={`${value}-${index}`}
              ref={index === 0 ? firstButton : undefined}
              type="button"
              data-tray-option
              className={cn(
                "aui-press border-border hover:border-foreground/35 inline-flex max-w-full items-center gap-1.5 rounded-sm border px-2 py-1 text-[11.5px]",
                deny ? "text-destructive" : "text-foreground",
              )}
              onClick={() => choose(value)}
            >
              <span className="text-muted-foreground font-mono text-[10px]">
                {index + 1}
              </span>
              <span className="truncate">{optionLabel(option)}</span>
            </button>
          );
        })}
        {decision.questions.length > 1 ? (
          <button
            type="button"
            className="text-muted-foreground hover:text-foreground border-0 bg-transparent text-[11px] underline-offset-2 hover:underline"
            onClick={() => {
              document
                .querySelector<HTMLElement>('[data-decision-card]')
                ?.scrollIntoView({ block: "center", behavior: "smooth" });
            }}
          >
            {t("ai.questionMore", { n: decision.questions.length - 1 })}
          </button>
        ) : null}
      </div>
    </div>
  );
};

/** Messages typed during a turn: shown as a queue, sent when that turn ends. */
const QueuedTurns: FC = () => {
  const session = useSession();
  const rows = session.queued.filter(
    (row) => row.conversation === session.activeId,
  );
  if (!rows.length) return null;
  return (
    <div
      data-slot="aui-queued-turns"
      className="aui-enter-soft flex flex-col gap-1 rounded-md border border-dashed border-border/80 p-1.5"
    >
      {rows.map((row) => (
        <div key={row.id} className="flex items-center gap-2 px-0.5">
          <span className="text-muted-foreground font-mono text-[10px]">
            {t("ai.queueHint")}
          </span>
          <span className="min-w-0 flex-1 truncate text-[11.5px]">
            {row.text || row.files.map((file) => file.name).join(", ")}
            {row.references.length ? ` · @${row.references.length}` : ""}
            {row.quote ? ` · ${t("ai.quote")}` : ""}
          </span>
          {!row.files.length && !row.references.length && !row.quote ? (
            <button
              type="button"
              className="text-muted-foreground hover:text-foreground shrink-0 border-0 bg-transparent text-[10.5px] underline-offset-2 hover:underline"
              onClick={() => void session.steerQueued(row.id)}
            >
              {t("ai.queueSteer")}
            </button>
          ) : null}
          <button
            type="button"
            className="text-muted-foreground hover:text-foreground shrink-0 border-0 bg-transparent"
            aria-label={t("ai.queueRemove")}
            onClick={() => session.removeQueued(row.id)}
          >
            <XIcon className="size-3" />
          </button>
        </div>
      ))}
      {session.queueHold ? (
        <button
          type="button"
          className="text-foreground self-start border-0 bg-transparent text-[11px] underline-offset-2 hover:underline"
          onClick={session.resumeQueue}
        >
          {t("ai.queueResume")}
        </button>
      ) : null}
    </div>
  );
};

export const Thread: FC<ThreadProps> = ({
  components = EMPTY_COMPONENTS,
  autoFocus = true,
}) => {
  const isEmpty = useAuiState(isNewChatView);

  return (
    <ThreadComponentsContext.Provider value={components}>
      <ThreadRoot isEmpty={isEmpty} autoFocus={autoFocus} />
    </ThreadComponentsContext.Provider>
  );
};

const ThreadRoot: FC<{ isEmpty: boolean; autoFocus: boolean }> = ({
  isEmpty,
  autoFocus,
}) => {
  const { Welcome = ThreadWelcome, ComposerBar } = useContext(ThreadComponentsContext);

  return (
    <ThreadPrimitive.Root
      className="aui-root aui-thread-root bg-background @container relative flex h-full flex-col"
      style={{
        ["--composer-bg" as string]: "var(--paper)",
      }}
    >
      <ThreadPrimitive.Viewport
        turnAnchor="top"
        data-slot="aui_thread-viewport"
        className="relative flex flex-1 flex-col overflow-x-auto overflow-y-scroll scroll-smooth"
      >
        <div
          className={cn(
            "mx-auto flex w-full max-w-(--thread-max-width) flex-1 flex-col px-4 pt-4",
            isEmpty && "justify-center",
          )}
        >
          <AuiIf condition={isNewChatView}>
            <Welcome />
          </AuiIf>
          <AuiIf condition={isHistoryLoadingView}>
            <ThreadHistorySkeleton />
          </AuiIf>

          <ThreadLoadEarlier />

          <div
            data-slot="aui_message-group"
            className="mb-36 flex flex-col gap-y-6 empty:hidden"
          >
            <ThreadPrimitive.Messages>
              {() => <ThreadMessage />}
            </ThreadPrimitive.Messages>
          </div>

          <ThreadPrimitive.ViewportFooter
            className={cn(
              "aui-thread-viewport-footer bg-background flex flex-col gap-4 overflow-visible pb-4 md:pb-6",
              !isEmpty &&
                "sticky bottom-0 mt-auto rounded-t-(--composer-radius)",
            )}
          >
            <ThreadScrollToBottom />
            <ThreadFollowupSuggestions />
            {ComposerBar ? <ComposerBar /> : null}
            <QueuedTurns />
            <PendingDecisionTray />
            <ActivityLine />
            <Composer autoFocus={autoFocus} />
            <AuiIf condition={(s) => isNewChatView(s) && s.composer.isEmpty}>
              <ThreadSuggestions />
            </AuiIf>
          </ThreadPrimitive.ViewportFooter>
        </div>
      </ThreadPrimitive.Viewport>
      <ThreadQuestionRail />
      <SelectionQuote />
    </ThreadPrimitive.Root>
  );
};

const ThreadMessage: FC = () => {
  const { AssistantMessage: AssistantMessageComponent = AssistantMessage } =
    useContext(ThreadComponentsContext);
  const role = useAuiState((s) => s.message.role);
  const isEditing = useAuiState((s) => s.message.composer.isEditing);
  const isSpoken = useAuiState((s) => s.message.metadata.modality === "voice");

  if (isEditing) return <EditComposer />;
  if (isSpoken) return <SpokenMessage />;
  if (role === "user") return <UserMessage />;
  return <AssistantMessageComponent />;
};

type VoiceRunPosition = "single" | "start" | "middle" | "end";

const useVoiceRunPosition = (): VoiceRunPosition =>
  useAuiState((s) => {
    const before =
      s.thread.messages[s.message.index - 1]?.metadata.modality === "voice";
    const after =
      s.thread.messages[s.message.index + 1]?.metadata.modality === "voice";
    if (before) return after ? "middle" : "end";
    return after ? "start" : "single";
  });

const SpokenText: TextMessagePartComponent = ({ text }) => (
  <p className="aui-spoken-message-text m-0">{text}</p>
);

const SpokenMessage: FC = () => {
  const role = useAuiState((s) => s.message.role);
  const position = useVoiceRunPosition();
  const isSpeaking = useAuiState(
    (s) =>
      s.message.role === "assistant" && s.message.status?.type === "running",
  );
  const opensExchange = position === "start" || position === "single";

  return (
    <MessagePrimitive.Root
      data-slot="aui_spoken-message-root"
      data-role={role}
      data-voice-run={position}
      className={cn(
        "aui-spoken-message bg-muted/40 mx-2 px-3 py-1.5 [contain-intrinsic-size:auto_48px] [content-visibility:auto]",
        position === "single" && "rounded-xl py-2",
        position === "start" && "rounded-t-xl pt-2",
        position === "middle" && "-mt-6",
        position === "end" && "-mt-6 rounded-b-xl pb-2",
      )}
    >
      {opensExchange && (
        <div
          data-slot="aui_spoken-exchange-header"
          className="text-muted-foreground mb-1.5 flex items-center gap-1.5 text-xs"
        >
          <PhoneIcon className="size-3" aria-hidden />
          <span>{t("ai.ui.voiceConversation")}</span>
        </div>
      )}
      <div
        data-slot="aui_spoken-message-content"
        className="text-foreground flex items-start gap-2 text-sm leading-relaxed"
      >
        <span className="text-muted-foreground mt-1 shrink-0" aria-hidden>
          {role === "user" ? (
            <MicIcon className="size-3.5" />
          ) : (
            <AudioLinesIcon className="size-3.5" />
          )}
        </span>
        <span className="sr-only">
          {role === "user" ? "You said" : "Assistant said"}
        </span>
        <div className="min-w-0 flex-1 wrap-break-word">
          <MessagePrimitive.Parts components={{ Text: SpokenText }} />
          {isSpeaking && (
            <span
              data-slot="aui_spoken-message-indicator"
              role="status"
              className="text-muted-foreground ms-1 animate-pulse font-sans"
              aria-label={t("ai.ui.assistantSpeaking")}
            >
              {"●"}</span>
          )}
        </div>
        <SpokenActionBar />
      </div>
    </MessagePrimitive.Root>
  );
};

const SpokenActionBar: FC = () => {
  return (
    <ActionBarPrimitive.Root
      hideWhenRunning
      autohide="always"
      className="aui-spoken-action-bar text-muted-foreground flex shrink-0 gap-1"
    >
      <ActionBarPrimitive.Copy asChild>
        <TooltipIconButton tooltip={t("ai.copyAnswer")} className="size-6">
          <AuiIf condition={(s) => s.message.isCopied}>
            <CheckIcon className="animate-in zoom-in-50 fade-in duration-200 ease-out" />
          </AuiIf>
          <AuiIf condition={(s) => !s.message.isCopied}>
            <CopyIcon className="animate-in zoom-in-75 fade-in duration-150" />
          </AuiIf>
        </TooltipIconButton>
      </ActionBarPrimitive.Copy>
    </ActionBarPrimitive.Root>
  );
};

const FOCUSABLE_SELECTOR =
  "a[href], button:not([disabled]), input:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex='-1']):not([disabled])";

const nextFocusable = (start: Element) => {
  for (
    let element = start.nextElementSibling;
    element;
    element = element.nextElementSibling
  ) {
    const target = element.matches(FOCUSABLE_SELECTOR)
      ? element
      : element.querySelector(FOCUSABLE_SELECTOR);
    if (target instanceof HTMLElement) return target;
  }
  return null;
};

const ThreadLoadEarlier: FC = () => {
  const visible = useAuiState(
    (s) => s.thread.hasEarlier || s.thread.isLoadingEarlier,
  );
  const loading = useAuiState((s) => s.thread.isLoadingEarlier);
  const slotRef = useRef<HTMLDivElement>(null);
  const focusedRef = useRef<Element | null>(null);

  // The last page removes the button; a keyboard user on it continues from the
  // next control in tab order rather than from the document body.
  useLayoutEffect(() => {
    const focused = focusedRef.current;
    const slot = slotRef.current;
    if (visible || !focused || focused.isConnected || !slot) return;
    focusedRef.current = null;
    const active = document.activeElement;
    if (active && active !== document.body) return;
    nextFocusable(slot)?.focus();
  }, [visible]);

  return (
    <div
      ref={slotRef}
      className="contents"
      onFocus={(event) => {
        focusedRef.current = event.target;
      }}
    >
      <span role="status" className="sr-only">
        {loading ? t("ai.loadingEarlier") : ""}
      </span>
      {visible && (
        <ThreadPrimitive.LoadEarlier asChild>
          <Button
            variant="ghost"
            size="sm"
            data-slot="aui_thread-load-earlier"
            className="aui-thread-load-earlier text-muted-foreground mb-6 self-center rounded-sm"
          >
            <span
              className={cn(loading && "shimmer motion-reduce:animate-none")}
            >
              {loading ? t("ai.loadingEarlier") : t("ai.loadEarlier")}
            </span>
          </Button>
        </ThreadPrimitive.LoadEarlier>
      )}
    </div>
  );
};

/** A tick per user question on a long thread; the current question is longer and darker. */
const ThreadQuestionRail: FC = () => {
  const count = useAuiState(
    (s) => s.thread.messages.filter((message) => message.role === "user").length,
  );
  const [active, setActive] = useState(0);

  useEffect(() => {
    if (count < 6) return;
    const viewport = document.querySelector<HTMLElement>(
      '[data-slot="aui_thread-viewport"]',
    );
    if (!viewport) return;
    const questions = () =>
      Array.from(
        viewport.querySelectorAll<HTMLElement>('[data-role="user"]'),
      );
    const update = () => {
      const top = viewport.scrollTop + viewport.clientHeight * 0.3;
      let index = 0;
      questions().forEach((element, position) => {
        const offset =
          element.getBoundingClientRect().top -
          viewport.getBoundingClientRect().top +
          viewport.scrollTop;
        if (offset <= top) index = position;
      });
      setActive(index);
    };
    viewport.addEventListener("scroll", update, { passive: true });
    update();
    return () => viewport.removeEventListener("scroll", update);
  }, [count]);

  if (count < 6) return null;
  return (
    <div
      data-slot="ai-question-rail"
      className="pointer-events-none absolute end-1.5 top-1/2 z-10 hidden -translate-y-1/2 flex-col items-center gap-1 @[420px]:flex"
    >
      {Array.from({ length: count }).map((_, index) => (
        <button
          key={index}
          type="button"
          aria-label={t("ai.questionRail", { n: index + 1 })}
          aria-current={index === active ? "true" : undefined}
          className={
            "pointer-events-auto w-1 border-0 p-0 rounded-full transition-all duration-150 motion-reduce:transition-none " +
            (index === active
              ? "h-4 bg-foreground/70"
              : "h-1.5 bg-foreground/20 hover:bg-foreground/45")
          }
          onClick={() => {
            const target = document.querySelectorAll<HTMLElement>(
              '[data-slot="aui_thread-viewport"] [data-role="user"]',
            )[index];
            target?.scrollIntoView({ block: "start", behavior: "smooth" });
          }}
        />
      ))}
    </div>
  );
};

/** Select text in the transcript, then attach it to the next turn as a quote. */
const SelectionQuote: FC = () => {
  const session = useSession();
  const [spot, setSpot] = useState<{ text: string; x: number; y: number } | null>(
    null,
  );

  useEffect(() => {
    const onUp = () => {
      const selection = window.getSelection();
      const text = selection?.toString().trim() || "";
      if (!selection || selection.rangeCount === 0 || !text || text.length > 2000) {
        setSpot(null);
        return;
      }
      const anchor = selection?.anchorNode;
      const element =
        anchor instanceof Element ? anchor : anchor?.parentElement;
      if (
        !element?.closest(".cixi-ai-root") ||
        element.closest(
          ".aui-composer-root, [role='dialog'], [data-slot='ai-command-palette']",
        )
      ) {
        setSpot(null);
        return;
      }
      const rect = selection.getRangeAt(0).getBoundingClientRect();
      if (!rect) return;
      // A selection at the top/edge of the viewport must still leave the button clickable.
      const x = Math.min(Math.max(rect.left + rect.width / 2, 16), window.innerWidth - 16);
      const y = Math.max(rect.top - 36, 8);
      setSpot({ text, x, y });
    };
    const onDown = (event: MouseEvent) => {
      if (!(event.target as HTMLElement)?.closest('[data-slot="ai-selection-quote"]')) {
        setSpot(null);
      }
    };
    const onScroll = () => setSpot(null);
    document.addEventListener("mouseup", onUp);
    document.addEventListener("mousedown", onDown);
    window.addEventListener("scroll", onScroll, true);
    return () => {
      document.removeEventListener("mouseup", onUp);
      document.removeEventListener("mousedown", onDown);
      window.removeEventListener("scroll", onScroll, true);
    };
  }, []);

  if (!spot) return null;
  return (
    <button
      type="button"
      data-slot="ai-selection-quote"
      style={{ left: spot.x, top: spot.y }}
      className="aui-enter-soft border-border bg-card text-foreground fixed z-40 -translate-x-1/2 rounded-md border px-2.5 py-1 text-[11px] shadow-(--shadow)"
      onMouseDown={(event) => event.preventDefault()}
      onClick={() => {
        session.setQuote(spot.text);
        setSpot(null);
      }}
    >
      {t("ai.quote")}
    </button>
  );
};

const ThreadScrollToBottom: FC = () => {
  const count = useAuiState(
    (s) => s.thread.messages.filter((message) => message.role === "assistant").length,
  );
  const [unread, setUnread] = useState(0);
  const seen = useRef(count);
  const atBottom = useRef(true);

  useEffect(() => {
    const viewport = document.querySelector<HTMLElement>(
      '[data-slot="aui_thread-viewport"]',
    );
    if (!viewport) return;
    const check = () => {
      atBottom.current =
        viewport.scrollHeight - viewport.scrollTop - viewport.clientHeight < 80;
      if (atBottom.current) {
        seen.current = count;
        setUnread(0);
      }
    };
    viewport.addEventListener("scroll", check, { passive: true });
    check();
    return () => viewport.removeEventListener("scroll", check);
  }, [count]);

  useEffect(() => {
    if (atBottom.current) {
      seen.current = count;
      setUnread(0);
    } else {
      setUnread(Math.max(0, count - seen.current));
    }
  }, [count]);

  return (
    <ThreadPrimitive.ScrollToBottom asChild>
      <TooltipIconButton
        tooltip={t("ai.ui.scrollToBottom")}
        variant="outline"
        className="aui-thread-scroll-to-bottom dark:border-border dark:bg-background dark:hover:bg-accent absolute -top-12 z-10 self-center rounded-sm p-4 disabled:invisible"
      >
        <ArrowDownIcon />
        {unread ? (
          <span
            data-slot="aui-new-count"
            className="aui-badge bg-(--accent) text-background absolute -end-1 -top-1 min-w-3.5 rounded-full px-1 text-center text-[9px] leading-3.5"
          >
            {unread > 99 ? "99+" : unread}
          </span>
        ) : null}
      </TooltipIconButton>
    </ThreadPrimitive.ScrollToBottom>
  );
};

const ThreadWelcome: FC = () => {
  return (
    <div className="aui-thread-welcome-root mb-6 flex flex-col px-2">
      <p className="aui-thread-welcome-message-inner aui-enter text-2xl font-medium tracking-tight">
        How can I help you today?
      </p>
    </div>
  );
};

const ThreadSuggestions: FC = () => {
  return (
    <div className="aui-thread-welcome-suggestions aui-stagger flex w-full flex-col">
      <ThreadPrimitive.Suggestions>
        {() => <ThreadSuggestionItem />}
      </ThreadPrimitive.Suggestions>
    </div>
  );
};

const ThreadSuggestionItem: FC = () => {
  return (
    <div className="aui-thread-welcome-suggestion-display aui-enter-soft">
      <SuggestionPrimitive.Trigger send asChild>
        <button
          type="button"
          className="aui-thread-welcome-suggestion aui-press group hover:bg-foreground/[0.03] focus-visible:ring-ring/50 flex w-full items-baseline gap-2.5 rounded-md px-2 py-2 text-start text-sm outline-none focus-visible:ring-1"
        >
          <span
            aria-hidden
            className="text-muted-foreground/60 group-hover:text-foreground font-mono text-xs transition-colors motion-reduce:transition-none"
          >
            {">"}
          </span>
          <span className="min-w-0 flex-1 truncate">
            <SuggestionPrimitive.Title className="aui-thread-welcome-suggestion-text-1 text-foreground" />{" "}
            <SuggestionPrimitive.Description className="aui-thread-welcome-suggestion-text-2 text-muted-foreground empty:hidden" />
          </span>
        </button>
      </SuggestionPrimitive.Trigger>
    </div>
  );
};

const Composer: FC<{ autoFocus: boolean }> = ({ autoFocus }) => {
  const aui = useAui();
  const session = useSession();
  return (
    <ComposerPrimitive.Root className="aui-composer-root relative flex w-full flex-col">
      <ComposerPrimitive.AttachmentDropzone asChild>
        <div
          data-slot="aui_composer-shell"
          className="border-border focus-within:border-foreground/40 data-[dragging=true]:border-ring flex w-full cursor-text flex-col gap-2 rounded-(--composer-radius) border bg-(--composer-bg) p-(--composer-padding) transition-[border-color,background-color] duration-200 ease-[var(--motion-ease-out)] data-[dragging=true]:border-dashed data-[dragging=true]:bg-[color-mix(in_oklab,var(--color-accent)_50%,var(--color-background))]"
        >
          <ComposerAttachments />
          <ComposerPrimitive.Input
            placeholder={t("ai.placeholder")}
            className="aui-composer-input caret-primary placeholder:text-muted-foreground/60 max-h-48 min-h-9 w-full resize-none bg-transparent px-2 py-1 text-[13px] leading-5 outline-none"
            rows={1}
            autoFocus={autoFocus}
            enterKeyHint="send"
            aria-label={t("ai.message")}
            onPaste={(event) => {
              const files = Array.from(event.clipboardData.files).filter((file) =>
                file.type.startsWith("image/"),
              );
              if (!files.length) return;
              event.preventDefault();
              for (const file of files) void aui.composer.addAttachment(file);
            }}
            onKeyDown={(event) => {
              if (
                event.key !== "Enter" ||
                event.shiftKey ||
                event.nativeEvent.isComposing ||
                !session.running
              ) {
                return;
              }
              const state = aui.composer.getState();
              if (!state.text.trim() || state.attachments.length) return;
              event.preventDefault();
              session.queueMessage(state.text);
              if (event.metaKey || event.ctrlKey) void session.stop(false);
              aui.composer.setText("");
            }}
          />
          <ComposerAction />
        </div>
      </ComposerPrimitive.AttachmentDropzone>
    </ComposerPrimitive.Root>
  );
};

const ComposerAction: FC = () => {
  const { ComposerExtra } = useContext(ThreadComponentsContext);
  const session = useSession();
  const aui = useAui();
  const text = useAuiState((s) => s.composer.text);
  const attachments = useAuiState((s) => s.composer.attachments.length);
  const canQueue = session.running && Boolean(text.trim()) && !attachments;

  return (
    <div className="aui-composer-action-wrapper relative flex items-center justify-between">
      {ComposerExtra ? (
        <div className="aui-composer-action-start flex items-center gap-1.5">
          <ComposerAddAttachment />
          <ComposerExtra />
        </div>
      ) : (
        <ComposerAddAttachment />
      )}
      <div className="flex items-center gap-1.5">
        <AuiIf condition={(s) => s.thread.capabilities.dictation}>
          <AuiIf condition={(s) => s.composer.dictation == null}>
            <ComposerPrimitive.Dictate asChild>
              <TooltipIconButton
                tooltip={t("ai.ui.voiceInput")}
                side="bottom"
                type="button"
                variant="ghost"
                size="icon"
                className="aui-composer-dictate aui-press text-muted-foreground hover:text-foreground size-7 rounded-sm"
                aria-label={t("ai.ui.startVoiceInput")}
              >
                <MicIcon className="aui-composer-dictate-icon size-4" />
              </TooltipIconButton>
            </ComposerPrimitive.Dictate>
          </AuiIf>
          <AuiIf condition={(s) => s.composer.dictation != null}>
            <ComposerPrimitive.StopDictation asChild>
              <TooltipIconButton
                tooltip={t("ai.ui.stopDictation")}
                side="bottom"
                type="button"
                variant="ghost"
                size="icon"
                className="aui-composer-stop-dictation text-destructive size-7 rounded-sm"
                aria-label={t("ai.ui.stopVoiceInput")}
              >
                <SquareIcon className="aui-composer-stop-dictation-icon size-3.5 animate-pulse fill-current" />
              </TooltipIconButton>
            </ComposerPrimitive.StopDictation>
          </AuiIf>
        </AuiIf>
        <AuiIf
          condition={(s) =>
            (!s.composer.canCancel ||
              (s.thread.voice !== undefined &&
                s.composer.submission === undefined)) &&
            !shouldShowComposerResume(s)
          }
        >
          <ComposerPrimitive.Send asChild>
            <TooltipIconButton
              tooltip={t("ai.send")}
              side="bottom"
              type="button"
              variant="outline"
              size="icon"
              className="aui-composer-send aui-press size-7 rounded-sm"
              aria-label={t("ai.send")}
            >
              <ArrowUpIcon className="aui-composer-send-icon size-4" />
            </TooltipIconButton>
          </ComposerPrimitive.Send>
        </AuiIf>
        <AuiIf condition={shouldShowComposerResume}>
          <ComposerPrimitive.Resume asChild>
            <TooltipIconButton
              tooltip={t("ai.ui.resumeGenerating")}
              side="bottom"
              type="button"
              variant="outline"
              size="icon"
              className="aui-composer-resume aui-press size-7 rounded-sm"
              aria-label={t("ai.ui.resumeGenerating")}
            >
              <PlayIcon className="aui-composer-resume-icon size-4" />
            </TooltipIconButton>
          </ComposerPrimitive.Resume>
        </AuiIf>
        {canQueue ? (
          <TooltipIconButton
            tooltip={t("ai.queueHint")}
            side="bottom"
            type="button"
            variant="ghost"
            size="icon"
            className="aui-composer-queue aui-press text-muted-foreground hover:text-foreground size-7 rounded-sm"
            aria-label={t("ai.queueHint")}
            onClick={() => {
              session.queueMessage(text);
              aui.composer.setText("");
            }}
          >
            <CornerDownLeftIcon className="aui-composer-queue-icon size-4" />
          </TooltipIconButton>
        ) : null}
        <AuiIf
          condition={(s) =>
            s.composer.canCancel &&
            (s.thread.voice === undefined ||
              s.composer.submission !== undefined)
          }
        >
          <ComposerPrimitive.Cancel asChild>
            <Button
              type="button"
              variant="outline"
              size="icon"
              className="aui-composer-cancel aui-press text-destructive size-7 rounded-sm"
              aria-label={t("ai.stop")}
            >
              <SquareIcon className="aui-composer-cancel-icon size-3.5 fill-current" />
            </Button>
          </ComposerPrimitive.Cancel>
        </AuiIf>
      </div>
    </div>
  );
};

const MessageError: FC = () => {
  return (
    <MessagePrimitive.Error>
      <ErrorPrimitive.Root className="aui-message-error-root group/error aui-enter border-destructive bg-destructive/10 text-destructive dark:bg-destructive/5 data-[run-state=in-progress]:border-border data-[run-state=in-progress]:bg-muted/40 data-[run-state=in-progress]:text-muted-foreground relative mt-2 flex flex-wrap items-center gap-x-3 gap-y-2 overflow-hidden rounded-md border p-3 text-sm data-[run-state=stale]:border-amber-500/40 data-[run-state=stale]:bg-amber-500/10 data-[run-state=stale]:text-amber-800 dark:text-red-200 dark:data-[run-state=stale]:bg-amber-500/5 dark:data-[run-state=stale]:text-amber-200">
        <span
          aria-hidden
          className="aui-rule pointer-events-none absolute inset-y-0 start-0 w-0.5 bg-current opacity-60 group-data-[run-state=in-progress]/error:hidden"
        />
        <TriangleAlertIcon className="hidden size-4 shrink-0 group-data-[run-state=stale]/error:block" />
        <Loader2Icon className="hidden size-4 shrink-0 animate-spin group-data-[run-state=in-progress]/error:block motion-reduce:animate-none" />
        <ErrorPrimitive.Message className="aui-message-error-message line-clamp-2 min-w-0 flex-1" />
        <AuiIf condition={(s) => Boolean(s.thread.canResume)}>
          <ActionBarPrimitive.Resume asChild>
            <Button
              variant="outline"
              size="sm"
              className="h-7 gap-1.5 border-amber-500/40 bg-transparent hover:bg-amber-500/15 disabled:hidden dark:border-amber-400/30"
            >
              <PlayIcon className="size-3.5" />
              {t("ai.ui.resume")}
            </Button>
          </ActionBarPrimitive.Resume>
        </AuiIf>
        <ActionBarPrimitive.RefreshRun asChild>
          <Button
            variant="ghost"
            size="sm"
            className="h-7 gap-1.5 disabled:hidden"
          >
            <RefreshCwIcon className="size-3.5" />
            {t("ai.retry")}
          </Button>
        </ActionBarPrimitive.RefreshRun>
      </ErrorPrimitive.Root>
    </MessagePrimitive.Error>
  );
};

const TurnReceipt: FC<{ messageId: string }> = ({ messageId }) => {
  const session = useSession();
  const item = session.items.find(
    (row): row is Extract<Item, { kind: "assistant" }> =>
      row.kind === "assistant" && row.id === messageId,
  );
  if (!item || item.status === "running" || !item.settledAt) return null;
  if (item.status === "paused" && !item.stopped) return null;
  const seconds = Math.max(0, (item.settledAt - item.startedAt) / 1000);
  const duration =
    seconds >= 60
      ? `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`
      : `${seconds.toFixed(1)}s`;
  const tools = item.blocks.filter((block) => block.type === "tool").length;
  const tokens = Number(
    item.usage?.total_tokens ??
      Number(item.usage?.prompt_tokens || 0) +
        Number(item.usage?.completion_tokens || 0),
  );
  const window = Number(item.contextWindow || item.usage?.context_window || 0);
  const context = window > 0 ? Math.round((Number(item.usage?.prompt_tokens || 0) / window) * 100) : 0;
  return (
    <span
      data-slot="turn-receipt"
      className="text-muted-foreground/70 inline-flex items-center gap-1.5 font-mono text-[10.5px] tabular-nums"
    >
      {item.stopped ? <span>{t("ai.turnStopped")}</span> : null}
      {item.status === "interrupted" && !item.stopped ? (
        <span>{t("ai.turnInterrupted")}</span>
      ) : null}
      {item.stopReason === "max_tokens" ? <span>{t("ai.turnTruncated")}</span> : null}
      <span>{duration}</span>
      {tools ? (
        <span>{t("ai.toolsUsed", { n: tools })}</span>
      ) : null}
      {tokens ? (
        <span>{t("ai.tokensUsed", { n: formatTokenCount(tokens) })}</span>
      ) : null}
      {context ? <span>{t("ai.contextUsed", { n: context })}</span> : null}
    </span>
  );
};

const AssistantMessage: FC = () => {
  const {
    Indicator,
    ToolFallback: ToolFallbackComponent = ToolFallback,
    ToolGroup,
    ReasoningGroup,
    TaskGroup: TaskGroupComponent,
  } = useContext(ThreadComponentsContext);
  const groupBy = TaskGroupComponent ? taskAwareGroupBy : messageGroupBy;
  /* The caret belongs to the answer's last text part, not to the whole turn: a tool card after
   * the paragraph means the model is doing, not writing, and a caret there would be a lie. */
  const streaming = useAuiState(
    (s) =>
      s.message.status?.type === "running" &&
      s.message.parts.at(-1)?.type === "text",
  );
  const messageId = useAuiState((s) => s.message.id);

  const ACTION_BAR_PT = "pt-1.5";
  // Keep the action bar inside the contained root's paint box, then cancel its reserved space in flow.
  const ACTION_BAR_HEIGHT = `min-h-7.5 ${ACTION_BAR_PT}`;

  return (
    <MessagePrimitive.Root
      data-slot="aui_assistant-message-root"
      data-role="assistant"
      className="aui-enter-soft relative -mb-7.5 pb-7.5 [contain-intrinsic-size:auto_200px] [content-visibility:auto]"
    >
      <div
        data-slot="aui_assistant-message-content"
        data-streaming={streaming || undefined}
        className="text-foreground px-2 leading-relaxed wrap-break-word"
      >
        <MessagePrimitive.GroupedParts groupBy={groupBy}>
          {({ part, children }) => {
            switch (part.type) {
              case "group-chainOfThought":
                return <div data-slot="aui_chain-of-thought">{children}</div>;
              case "group-task":
                return TaskGroupComponent ? (
                  <TaskGroupComponent group={part} />
                ) : null;
              case "group-tool":
                if (ToolGroup) {
                  return <ToolGroup group={part}>{children}</ToolGroup>;
                }
                return (
                  <DefaultToolGroup group={part}>{children}</DefaultToolGroup>
                );
              case "group-reasoning": {
                if (ReasoningGroup) {
                  return (
                    <ReasoningGroup group={part}>{children}</ReasoningGroup>
                  );
                }
                const running = part.status.type === "running";
                return (
                  // A compact chip, not a full-width panel: reasoning is a secondary note, and the
                  // padded `muted` box made a small label look like a section of the answer.
                  <ReasoningRoot
                    streaming={running}
                    variant="ghost"
                    className="mb-1.5 w-full"
                  >
                    <ReasoningTrigger
                      active={running}
                      duration={reasoningDuration(part.timing)}
                      className="max-w-full rounded-md border-s-0 bg-muted/40 px-2 py-1 text-[11px] leading-none hover:bg-muted/70 [&_svg]:size-3.5"
                    />
                    <ReasoningContent aria-busy={running}>
                      <ReasoningText>{children}</ReasoningText>
                    </ReasoningContent>
                  </ReasoningRoot>
                );
              }
              case "text":
                return <MarkdownText />;
              case "reasoning":
                return <Reasoning {...part} />;
              case "tool-call":
                return part.toolUI ?? <ToolFallbackComponent {...part} />;
              case "data":
                return part.dataRendererUI;
              case "file":
                return (
                  <div data-slot="aui_assistant-message-file" className="py-1">
                    <MessageFile {...part} />
                  </div>
                );
              case "image":
                return (
                  <div data-slot="aui_assistant-message-image" className="py-1">
                    <MessageImage {...part} />
                  </div>
                );
              case "indicator":
                return Indicator ? (
                  <Indicator />
                ) : (
                  <ThinkingIndicator
                    data-slot="aui_assistant-message-indicator"
                    label={t("ai.ui.assistantWorking")}
                  />
                );
              default:
                return null;
            }
          }}
        </MessagePrimitive.GroupedParts>
        <MessageError />
      </div>

      <div
        data-slot="aui_assistant-message-footer"
        className={cn("ms-2 flex items-center", ACTION_BAR_HEIGHT)}
      >
        <BranchPicker />
        <TurnReceipt messageId={messageId} />
        <AssistantActionBar />
      </div>
    </MessagePrimitive.Root>
  );
};

const AssistantActionBar: FC = () => {
  /* The actions exist while the turn runs but are hidden; the animation has to start when the
   * turn settles, not when the node mounted. Reading completion adds the class at that moment. */
  const complete = useAuiState((s) => s.message.status?.type === "complete");
  return (
    <ActionBarPrimitive.Root
      hideWhenRunning
      autohide="not-last"
      className={cn(
        // The receipt is 10.5px text: a real gap sets the actions apart from it, and the
        // default 16px glyphs read as abrupt next to it, so they drop one step (the 24px
        // button box keeps the click target).
        "aui-assistant-action-bar-root text-muted-foreground col-start-3 row-start-2 ms-2 flex items-center gap-1 [&_.aui-button-icon_svg:not([class*='size-'])]:size-3.5",
        complete && "aui-enter-soft [animation-delay:80ms]",
      )}
    >
      <ActionBarPrimitive.Copy asChild>
        <TooltipIconButton tooltip={t("ai.copyAnswer")}>
          <AuiIf condition={(s) => s.message.isCopied}>
            <CheckIcon className="animate-in zoom-in-50 fade-in duration-200 ease-out" />
          </AuiIf>
          <AuiIf condition={(s) => !s.message.isCopied}>
            <CopyIcon className="animate-in zoom-in-75 fade-in duration-150" />
          </AuiIf>
        </TooltipIconButton>
      </ActionBarPrimitive.Copy>
      <AuiIf condition={(s) => s.thread.capabilities.feedback}>
        <ActionBarPrimitive.FeedbackPositive asChild>
          <TooltipIconButton
            tooltip={t("ai.ui.helpful")}
            className="data-[submitted=true]:bg-accent data-[submitted=true]:text-accent-foreground"
          >
            <ThumbsUpIcon />
          </TooltipIconButton>
        </ActionBarPrimitive.FeedbackPositive>
        <ActionBarPrimitive.FeedbackNegative asChild>
          <TooltipIconButton
            tooltip={t("ai.ui.notHelpful")}
            className="data-[submitted=true]:bg-accent data-[submitted=true]:text-accent-foreground"
          >
            <ThumbsDownIcon />
          </TooltipIconButton>
        </ActionBarPrimitive.FeedbackNegative>
      </AuiIf>
      <ActionBarPrimitive.Reload asChild>
        <TooltipIconButton tooltip={t("ai.retry")}>
          <RefreshCwIcon />
        </TooltipIconButton>
      </ActionBarPrimitive.Reload>
      <ActionBarMorePrimitive.Root>
        <ActionBarMorePrimitive.Trigger asChild>
          <TooltipIconButton
            tooltip={t("ai.more")}
            className="data-[state=open]:bg-accent"
          >
            <MoreHorizontalIcon />
          </TooltipIconButton>
        </ActionBarMorePrimitive.Trigger>
        <ActionBarMorePrimitive.Content
          side="bottom"
          align="start"
          sideOffset={6}
          className="aui-action-bar-more-content bg-popover text-popover-foreground data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95 data-[state=open]:animate-in data-[state=closed]:fade-out-0 data-[state=closed]:zoom-out-95 data-[state=closed]:animate-out data-[side=bottom]:slide-in-from-top-2 data-[side=left]:slide-in-from-right-2 data-[side=right]:slide-in-from-left-2 data-[side=top]:slide-in-from-bottom-2 z-50 min-w-[8rem] overflow-hidden rounded-xl border p-1.5"
        >
          <ActionBarPrimitive.ExportMarkdown asChild>
            <ActionBarMorePrimitive.Item className="aui-action-bar-more-item hover:bg-accent hover:text-accent-foreground focus:bg-accent focus:text-accent-foreground flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-sm outline-none select-none">
              <DownloadIcon className="size-4" />
              {t("ai.ui.exportMarkdown")}
            </ActionBarMorePrimitive.Item>
          </ActionBarPrimitive.ExportMarkdown>
        </ActionBarMorePrimitive.Content>
      </ActionBarMorePrimitive.Root>
    </ActionBarPrimitive.Root>
  );
};

const MessageFile: FileMessagePartComponent = (part) => {
  const image =
    typeof part.mimeType === "string" &&
    typeof part.data === "string" &&
    part.mimeType.toLowerCase().startsWith("image/")
      ? getFileHref(part.data, part.mimeType, part.sourceType)
      : null;
  if (!image) return <File {...part} />;
  return (
    <MessageImage
      type="image"
      image={image}
      status={part.status}
      {...(typeof part.filename === "string" && { filename: part.filename })}
    />
  );
};

const UserFilePart: FileMessagePartComponent = (part) => (
  <div data-slot="aui_user-message-file" className="py-1">
    <MessageFile {...part} />
  </div>
);

const UserImagePart: ImageMessagePartComponent = (part) => (
  <div data-slot="aui_user-message-image" className="py-1">
    <MessageImage {...part} />
  </div>
);

const UserMessage: FC = () => {
  const session = useSession();
  const messageId = useAuiState((s) => s.message.id);
  return (
    <MessagePrimitive.Root
      data-slot="aui_user-message-root"
      className="aui-enter-soft group grid auto-rows-auto grid-cols-[minmax(72px,1fr)_auto] content-start gap-y-2 px-2 [contain-intrinsic-size:auto_200px] [content-visibility:auto] [&:where(>*)]:col-start-2"
      data-role="user"
    >
      <UserMessageAttachments />

      <div className="aui-user-message-content-wrapper relative col-start-2 min-w-0">
        <div className="aui-user-message-content peer bg-muted text-foreground rounded-(--composer-radius) px-4 py-2 wrap-break-word empty:hidden">
          <MessagePrimitive.Parts
            components={{ File: UserFilePart, Image: UserImagePart }}
          />
        </div>
        <div className="aui-user-action-bar-wrapper absolute start-0 top-1/2 -translate-x-full -translate-y-1/2 pe-2 peer-empty:hidden rtl:translate-x-full">
          <UserActionBar />
        </div>
      </div>

      <BranchPicker
        data-slot="aui_user-branch-picker"
        className="col-span-full col-start-1 -me-1 justify-end"
      />
    </MessagePrimitive.Root>
  );
};

const UserActionBar: FC = () => {
  const session = useSession();
  const messageId = useAuiState((s) => s.message.id);
  return (
    <button
      type="button"
      data-slot="ai-user-branch"
      className="text-muted-foreground hover:text-foreground border-0 bg-transparent text-[11px] opacity-0 transition-opacity group-hover:opacity-100 motion-reduce:transition-none"
      onClick={() => void session.branch(messageId)}
    >
      {t("ai.branch")}
    </button>
  );
};

const EditComposer: FC = () => {
  return (
    <MessagePrimitive.Root
      data-slot="aui_edit-composer-wrapper"
      className="flex flex-col px-2 [contain-intrinsic-size:auto_200px] [content-visibility:auto]"
    >
      <ComposerPrimitive.Root className="aui-edit-composer-root border-border focus-within:border-foreground/40 ms-auto flex w-full max-w-[85%] cursor-text flex-col rounded-(--composer-radius) border bg-(--composer-bg) transition-[border-color,background-color] duration-200 ease-[var(--motion-ease-out)]">
        <ComposerPrimitive.Input
          className="aui-edit-composer-input text-foreground min-h-14 w-full resize-none bg-transparent px-4 pt-3 pb-1 text-base outline-none"
          autoFocus
        />
        <div className="aui-edit-composer-footer mx-2.5 mb-2.5 flex items-center gap-1.5 self-end">
          <ComposerPrimitive.Cancel asChild>
            <Button variant="ghost" size="sm" className="h-8 px-3">
              {t("ai.ui.cancel")}
            </Button>
          </ComposerPrimitive.Cancel>
          <ComposerPrimitive.Send asChild>
            <Button size="sm" className="h-8 px-3">
              {t("ai.ui.update")}
            </Button>
          </ComposerPrimitive.Send>
        </div>
      </ComposerPrimitive.Root>
    </MessagePrimitive.Root>
  );
};

const BranchPicker: FC<BranchPickerPrimitive.Root.Props> = ({
  className,
  ...rest
}) => {
  return (
    <BranchPickerPrimitive.Root
      hideWhenSingleBranch
      className={cn(
        "aui-branch-picker-root text-muted-foreground -ms-2 me-2 inline-flex items-center text-xs",
        className,
      )}
      {...rest}
    >
      <BranchPickerPrimitive.Previous asChild>
        <TooltipIconButton tooltip={t("ai.ui.previous")}>
          <ChevronLeftIcon />
        </TooltipIconButton>
      </BranchPickerPrimitive.Previous>
      <span className="aui-branch-picker-state font-medium">
        <BranchPickerPrimitive.Number /> / <BranchPickerPrimitive.Count />
      </span>
      <BranchPickerPrimitive.Next asChild>
        <TooltipIconButton tooltip={t("ai.ui.next")}>
          <ChevronRightIcon />
        </TooltipIconButton>
      </BranchPickerPrimitive.Next>
    </BranchPickerPrimitive.Root>
  );
};
