"use client";

import { CheckIcon, ChevronRightIcon, XIcon, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import {
  CollapsibleRoot as Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "./collapsible-root";
import { collapsePanel, field, mono, ShimmerLabel, SwapLabel } from "./surfaces";

export interface ToolCallProps {
  icon: LucideIcon;
  label: string;
  activeLabel: string;
  query: string;
  request: string;
  result: string;
  running: boolean;
  failed?: boolean;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  children?: ReactNode;
  className?: string;
}

export function ToolCall({
  icon: Icon,
  label,
  activeLabel,
  query,
  request,
  result,
  running,
  failed = false,
  open,
  onOpenChange,
  children,
  className,
}: ToolCallProps) {
  return (
    <Collapsible
      data-slot="tool-call"
      open={open}
      onOpenChange={onOpenChange}
      className={cn("w-full max-w-sm", className)}
    >
      <CollapsibleTrigger className="group/trigger text-muted-foreground hover:text-foreground/90 flex w-full items-center gap-2 rounded-md py-1 text-start text-[13.5px] transition-colors outline-none">
        <span className="relative flex size-4 shrink-0 items-center justify-center">
          <Icon
            aria-hidden="true"
            className={cn(
              "size-3.5 transition-opacity duration-150",
              open
                ? "opacity-0"
                : "group-hover/trigger:opacity-0 group-focus-visible/trigger:opacity-0",
            )}
          />
          <ChevronRightIcon
            aria-hidden="true"
            className={cn(
              "absolute size-3.5 opacity-0 transition-[opacity,transform] duration-200 ease-[cubic-bezier(0.32,0.72,0,1)] group-hover/trigger:opacity-100 group-focus-visible/trigger:opacity-100 motion-reduce:transition-none",
              open && "rotate-90 opacity-100",
            )}
          />
        </span>
        <SwapLabel active={running ? 0 : 1} className="shrink-0 text-start whitespace-nowrap">
          <ShimmerLabel active={running} className="relative inline-block leading-none">
            {activeLabel}
          </ShimmerLabel>
          <>{label}</>
        </SwapLabel>
        <span
          className={cn(
            mono,
            "bg-foreground/[0.06] text-foreground/70 min-w-0 truncate rounded-md px-1.5 py-0.5",
          )}
        >
          {query}
        </span>
        <span className="ms-auto flex w-4 shrink-0 items-center justify-end">
          {running ? null : failed ? (
            <XIcon
              role="img"
              aria-label="Failed"
              className="fade-in zoom-in-90 animate-in size-3.5 text-red-500 duration-200"
            />
          ) : (
            <CheckIcon className="fade-in zoom-in-90 animate-in size-3.5 text-emerald-500 duration-200" />
          )}
        </span>
      </CollapsibleTrigger>
      <CollapsibleContent className={cn(collapsePanel, "outline-none")}>
        <div className={cn(field, "mt-2 overflow-hidden rounded-2xl text-xs")}>
          <div className="grid gap-y-2.5 px-3.5 py-2.5">
            <div
              data-slot="tool-call-row"
              className="grid min-w-0 grid-cols-[3.75rem_minmax(0,1fr)] items-start gap-x-3"
            >
              <p data-slot="tool-call-request" className={cn(mono, "text-muted-foreground pt-px")}>
                Request
              </p>
              <p className="text-muted-foreground min-w-0 font-mono break-words">{request}</p>
            </div>
            <div
              data-slot="tool-call-row"
              className="grid min-w-0 grid-cols-[3.75rem_minmax(0,1fr)] items-start gap-x-3"
            >
              <p data-slot="tool-call-result" className={cn(mono, "text-muted-foreground pt-px")}>
                Result
              </p>
              <p className="text-foreground/90 min-w-0 break-words">{result}</p>
            </div>
          </div>
          {children ? <div className="space-y-2 px-3.5 pb-3.5">{children}</div> : null}
        </div>
      </CollapsibleContent>
    </Collapsible>
  );
}
