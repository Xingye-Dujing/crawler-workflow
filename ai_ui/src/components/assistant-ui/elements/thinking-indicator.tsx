"use client";

import { useEffect, useState, type ComponentProps } from "react";
import { cn } from "@/lib/utils";
import { elapsedLabel } from "@/motion";
import { mono } from "./surfaces";

/** A wait is easier to sit through when it is measured. Nothing is invented: the number is the
 *  time since this indicator mounted, and it only appears once the wait is longer than a blink. */
function useElapsed(): string {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => {
    const startedAt = Date.now();
    const timer = window.setInterval(() => {
      setSeconds(Math.floor((Date.now() - startedAt) / 1000));
    }, 500);
    return () => window.clearInterval(timer);
  }, []);
  return elapsedLabel(seconds);
}

export function ThinkingIndicator({
  label,
  elapsed,
  className,
  ...props
}: Omit<ComponentProps<"div">, "children" | "label" | "elapsed"> & {
  label: string;
  elapsed?: string;
}) {
  const measured = useElapsed();
  const time = elapsed ?? measured;

  return (
    <div
      data-slot="thinking-indicator"
      role="status"
      aria-live="polite"
      className={cn(
        "text-muted-foreground flex items-center gap-2.5 text-sm",
        className,
      )}

      {...props}
    >
      <span aria-hidden className="aui-trace text-foreground/55" />
      <span
        key={label}
        className="aui-enter-soft shimmer relative inline-block min-w-0 truncate leading-tight text-foreground/70 [--shimmer-speed:90]"
      >
        {label}
      </span>
      {time ? (
        <span
          aria-hidden
          className={cn(
            mono,
            "text-muted-foreground/70 shrink-0 tabular-nums",
          )}
        >
          {time}
        </span>
      ) : null}
    </div>
  );
}
