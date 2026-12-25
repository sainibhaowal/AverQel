"use client";

import React, { createContext } from "react";
import { motion } from "framer-motion";

export interface BriefingEmailActionPayload {
  id: string;
  subject: string;
  from?: string;
  snippet?: string;
}

export interface BriefingOpenUIActions {
  onEmailToTodo?: (email: BriefingEmailActionPayload) => Promise<void> | void;
}

export const BriefingActionsContext = createContext<BriefingOpenUIActions>({});

export function BriefingActionsProvider({
  value,
  children,
}: {
  value: BriefingOpenUIActions;
  children: React.ReactNode;
}) {
  return (
    <BriefingActionsContext.Provider value={value}>
      {children}
    </BriefingActionsContext.Provider>
  );
}

export const STREAM_EASE = [0.22, 1, 0.36, 1] as const;

export function StreamReveal({
  children,
  className = "",
  delay = 0,
}: {
  children: React.ReactNode;
  className?: string;
  delay?: number;
}) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 10, scale: 0.988 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ duration: 0.28, delay, ease: STREAM_EASE }}
      className={className}
    >
      {children}
    </motion.div>
  );
}

export const TONE_BADGE_MAP: Record<string, string> = {
  neutral: "border-border bg-surface-1/75 text-foreground/80",
  teal: "border-[#0f766e]/30 bg-[#0f766e]/10 text-[#0f766e] dark:text-teal-300",
  success: "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
  warning: "border-amber-500/30 bg-amber-500/10 text-amber-800 dark:text-amber-300",
  danger: "border-rose-500/30 bg-rose-500/10 text-rose-700 dark:text-rose-300",
};
