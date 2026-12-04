"use client";

import { AnimatePresence, motion } from "framer-motion";
import { Moon, Sun } from "lucide-react";

type Theme = "dark" | "light";

export default function ThemeModeIcon({ theme }: { theme: Theme }) {
  return (
    <span aria-hidden="true" className="inline-grid place-items-center">
      <AnimatePresence initial={false} mode="sync">
        <motion.span
          key={theme}
          aria-hidden="true"
          initial={{ opacity: 0, rotate: theme === "dark" ? -90 : 90, scale: 0.7 }}
          animate={{ opacity: 1, rotate: 0, scale: 1 }}
          exit={{ opacity: 0, rotate: theme === "dark" ? 90 : -90, scale: 0.7 }}
          transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
          className="col-start-1 row-start-1 inline-flex"
        >
          {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
        </motion.span>
      </AnimatePresence>
    </span>
  );
}
