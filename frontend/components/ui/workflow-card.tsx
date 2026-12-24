"use client";

import { createElement, isValidElement, type FC, type ReactNode } from "react";
import {
  Bell,
  Brain,
  Calendar,
  CheckCircle2,
  Code2,
  FileText,
  Loader2,
  Mail,
  Play,
  Search,
  Sparkles,
  Target,
  Zap,
} from "lucide-react";

import { cn } from "@/lib/utils";

export interface ToolCategoryConfig {
  icon?: React.ComponentType<{ className?: string }> | ReactNode;
  imageUrl?: string;
  bgColor: string;
  iconColor: string;
}

const defaultToolCategoryConfig: Record<string, ToolCategoryConfig> = {
  productivity: {
    icon: CheckCircle2,
    bgColor: "bg-emerald-500/20",
    iconColor: "text-emerald-600 dark:text-emerald-400",
  },
  documents: {
    icon: FileText,
    bgColor: "bg-orange-500/20",
    iconColor: "text-orange-600 dark:text-orange-400",
  },
  development: {
    icon: Code2,
    bgColor: "bg-sky-500/20",
    iconColor: "text-cyan-600 dark:text-cyan-400",
  },
  linear: {
    icon: Code2,
    bgColor: "bg-indigo-500/15",
    iconColor: "text-indigo-600 dark:text-indigo-400",
  },
  notion: {
    icon: FileText,
    bgColor: "bg-slate-500/15",
    iconColor: "text-slate-700 dark:text-zinc-200",
  },
  slack: {
    icon: Bell,
    bgColor: "bg-amber-500/20",
    iconColor: "text-amber-600 dark:text-amber-400",
  },
  google: {
    icon: Search,
    bgColor: "bg-sky-500/15",
    iconColor: "text-sky-600 dark:text-sky-400",
  },
  memory: {
    icon: Brain,
    bgColor: "bg-indigo-500/20",
    iconColor: "text-indigo-600 dark:text-indigo-400",
  },
  creative: {
    icon: Sparkles,
    bgColor: "bg-pink-500/20",
    iconColor: "text-pink-600 dark:text-pink-400",
  },
  goal_tracking: {
    icon: Target,
    bgColor: "bg-emerald-500/20",
    iconColor: "text-emerald-600 dark:text-emerald-400",
  },
  notifications: {
    icon: Bell,
    bgColor: "bg-yellow-500/20",
    iconColor: "text-yellow-600 dark:text-yellow-400",
  },
  email: {
    icon: Mail,
    bgColor: "bg-sky-500/20",
    iconColor: "text-blue-600 dark:text-blue-400",
  },
  calendar: {
    icon: Calendar,
    bgColor: "bg-purple-500/20",
    iconColor: "text-purple-600 dark:text-purple-400",
  },
  search: {
    icon: Search,
    bgColor: "bg-teal-500/20",
    iconColor: "text-teal-600 dark:text-teal-400",
  },
  general: {
    icon: Zap,
    bgColor: "bg-slate-500/20",
    iconColor: "text-slate-600 dark:text-zinc-400",
  },
};

export interface WorkflowStep {
  id: string;
  title: string;
  description?: string;
  toolCategory: string;
}

export interface WorkflowCardProps {
  title: string;
  description?: string;
  steps: WorkflowStep[];
  totalExecutions?: number;
  isActivated?: boolean;
  triggerLabel?: string;
  variant?: "user" | "explore" | "suggestion";
  actionLabel?: string;
  isLoading?: boolean;
  onAction?: () => void;
  onClick?: () => void;
  showDescriptionAsTooltip?: boolean;
  className?: string;
  categoryConfig?: Record<string, ToolCategoryConfig>;
}

export function formatRunCount(count: number): string {
  if (count >= 1_000_000) return `${(count / 1_000_000).toFixed(1)}M runs`;
  if (count >= 1_000) return `${(count / 1_000).toFixed(1)}K runs`;
  return `${count} runs`;
}

const CategoryIcon: FC<{
  category: string;
  className?: string;
  config?: Record<string, ToolCategoryConfig>;
}> = ({ category, className, config }) => {
  const normalized = category.toLowerCase();
  const categoryConfig =
    config?.[category] ??
    config?.[normalized] ??
    defaultToolCategoryConfig[normalized] ??
    defaultToolCategoryConfig.general;

  const IconComp = categoryConfig.icon;

  return (
    <div
      className={cn(
        "rounded-lg border border-slate-900/10 p-1.5 shadow-sm dark:border-white/10",
        categoryConfig.bgColor,
        className,
      )}
    >
      <div
        className={cn(
          "flex h-5 w-5 items-center justify-center overflow-hidden rounded",
          categoryConfig.iconColor,
        )}
      >
        {categoryConfig.imageUrl ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={categoryConfig.imageUrl}
            alt={category}
            width={20}
            height={20}
            className="h-full w-full object-cover"
          />
        ) : IconComp ? (
          isValidElement(IconComp) ? (
            IconComp
          ) : (
            createElement(IconComp as React.ComponentType<{ className?: string }>, {
              className: "h-4 w-4",
            })
          )
        ) : (
          <Zap className="h-4 w-4" />
        )}
      </div>
    </div>
  );
};

export const WorkflowCard: FC<WorkflowCardProps> = ({
  title,
  description,
  steps,
  totalExecutions = 0,
  isActivated = false,
  triggerLabel,
  variant = "explore",
  actionLabel,
  isLoading = false,
  onAction,
  onClick,
  showDescriptionAsTooltip = false,
  className,
  categoryConfig,
}) => {
  const categories = [...new Set(steps.map((step) => step.toolCategory))];
  const displayIcons = categories.slice(0, 3);

  const buttonLabel = actionLabel || (variant === "user" ? "Run" : "Create");
  const buttonVariant = variant === "user" ? "flat" : "solid";

  return (
    <div
      className={cn(
        "group relative z-[1] flex h-full min-h-fit w-full flex-col gap-2.5 rounded-3xl border border-slate-900/10 bg-white/85 p-4 shadow-sm backdrop-blur-md transition-all select-none dark:border-white/10 dark:bg-zinc-900/85",
        onClick &&
          "cursor-pointer hover:bg-surface-0/85 dark:hover:bg-zinc-800/90",
        className,
      )}
      data-workflow-card="true"
      title={showDescriptionAsTooltip ? description : undefined}
      onClick={onClick}
      onKeyDown={(e) => {
        if (onClick && (e.key === "Enter" || e.key === " ")) {
          e.preventDefault();
          onClick();
        }
      }}
      role={onClick ? "button" : undefined}
      tabIndex={onClick ? 0 : undefined}
    >
      {/* Tool icons with alternating rotation + activation badge */}
      <div className="flex items-start justify-between gap-2">
        <div className="flex min-h-8 items-center -space-x-1.5">
          {displayIcons.map((category, index) => (
            <div
              key={category}
              className="relative flex min-w-8 items-center justify-center"
              style={{
                transform:
                  displayIcons.length > 1
                    ? index % 2 === 0
                      ? "rotate(8deg)"
                      : "rotate(-8deg)"
                    : "none",
                zIndex: index,
              }}
            >
              <CategoryIcon category={category} config={categoryConfig} />
            </div>
          ))}
          {categories.length > 3 && (
            <div className="z-[0] flex size-[34px] min-h-[34px] min-w-[34px] items-center justify-center rounded-lg bg-slate-200/70 text-xs font-semibold text-slate-600 dark:bg-zinc-700/70 dark:text-zinc-300">
              +{categories.length - 3}
            </div>
          )}
        </div>

        {variant === "user" && (
          <span
            className={cn(
              "rounded-full px-2.5 py-0.5 text-xs font-semibold",
              isActivated
                ? "bg-emerald-500/20 text-emerald-700 dark:text-emerald-400"
                : "bg-slate-200 text-slate-600 dark:bg-zinc-700 dark:text-zinc-400",
            )}
          >
            {isActivated ? "Active" : "Inactive"}
          </span>
        )}
      </div>

      {/* Title & description */}
      <div>
        <h3 className="line-clamp-2 text-start text-base font-semibold text-slate-900 dark:text-white">
          {title}
        </h3>
        {!showDescriptionAsTooltip && description && (
          <p className="mt-1 line-clamp-2 min-h-8 text-start text-xs leading-relaxed text-slate-600 dark:text-zinc-400">
            {description}
          </p>
        )}
      </div>

      {/* Footer */}
      <div className="mt-auto pt-1">
        <div className="flex items-center justify-between gap-2">
          <div className="space-y-1">
            {triggerLabel && (
              <div className="flex items-center gap-1 text-xs text-slate-500 dark:text-zinc-400">
                <Zap className="h-3 w-3 shrink-0" />
                <span>{triggerLabel}</span>
              </div>
            )}

            {totalExecutions > 0 && (
              <div className="flex items-center gap-1 text-xs text-slate-500 dark:text-zinc-400">
                <Play className="h-3 w-3 shrink-0" />
                <span className="text-nowrap">
                  {formatRunCount(totalExecutions)}
                </span>
              </div>
            )}
          </div>

          {onAction && (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                onAction();
              }}
              disabled={isLoading}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-semibold transition-colors",
                buttonVariant === "solid"
                  ? "bg-sky-600 text-white hover:bg-sky-500 dark:bg-sky-500 dark:hover:bg-sky-400"
                  : "bg-sky-500/15 text-sky-700 hover:bg-sky-500/25 dark:text-sky-300 dark:hover:bg-sky-500/25",
                isLoading && "cursor-not-allowed opacity-60",
              )}
            >
              {isLoading ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <>
                  <span>{buttonLabel}</span>
                  <Zap className="h-3.5 w-3.5" />
                </>
              )}
            </button>
          )}
        </div>
      </div>
    </div>
  );
};
