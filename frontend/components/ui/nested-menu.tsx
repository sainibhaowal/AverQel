"use client";

import * as React from "react";
import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ChevronRight } from "lucide-react";

import { cn } from "@/lib/utils";

export interface NestedMenuItem {
  key: string;
  label: string;
  icon?: React.ComponentType<{ className?: string }>;
  onSelect?: () => void;
  hasSubmenu?: boolean;
  submenuItems?: NestedMenuItem[];
  variant?: "default" | "danger";
  className?: string;
  iconColor?: string;
  separator?: boolean;
}

export interface NestedMenuSectionProps {
  title?: string;
  items: NestedMenuItem[];
  showDivider?: boolean;
}

export function useNestedMenu() {
  const [isOpen, setIsOpen] = useState(false);
  const [itemRef, setItemRef] = useState<HTMLElement | null>(null);
  const timeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const handleMouseEnter = useCallback((e: React.MouseEvent<HTMLElement>) => {
    if (timeoutRef.current) {
      clearTimeout(timeoutRef.current);
      timeoutRef.current = null;
    }
    setItemRef(e.currentTarget as HTMLElement);
    setIsOpen(true);
  }, []);

  const handleMouseLeave = useCallback(() => {
    timeoutRef.current = setTimeout(() => {
      setIsOpen(false);
    }, 220);
  }, []);

  const cancelClose = useCallback(() => {
    if (timeoutRef.current) {
      clearTimeout(timeoutRef.current);
      timeoutRef.current = null;
    }
  }, []);

  useEffect(() => {
    return () => {
      if (timeoutRef.current) {
        clearTimeout(timeoutRef.current);
      }
    };
  }, []);

  return {
    isOpen,
    setIsOpen,
    itemRef,
    handleMouseEnter,
    handleMouseLeave,
    cancelClose,
  };
}

export interface NestedMenuTooltipProps {
  isOpen: boolean;
  onOpenChange: (open: boolean) => void;
  itemRef: HTMLElement | null;
  menuItems: NestedMenuItem[];
  iconClassName?: string;
  className?: string;
  onMouseEnter?: () => void;
  onMouseLeave?: () => void;
}

export function NestedMenuTooltip({
  isOpen,
  onOpenChange,
  itemRef,
  menuItems,
  iconClassName = "h-4 w-4",
  className,
  onMouseEnter,
  onMouseLeave,
}: NestedMenuTooltipProps) {
  if (!itemRef || !isOpen || typeof document === "undefined") return null;

  const rect = itemRef.getBoundingClientRect();
  const left = Math.min(
    typeof window !== "undefined" ? window.innerWidth - 200 : rect.right + 8,
    rect.right + 8,
  );
  const top = Math.max(8, rect.top);

  return createPortal(
    <div
      role="menu"
      data-nested-submenu="true"
      onMouseEnter={onMouseEnter}
      onMouseLeave={onMouseLeave}
      className={cn(
        "fixed z-[60] min-w-[180px] overflow-hidden rounded-xl border border-slate-900/12 bg-white/95 p-1 text-slate-900 shadow-xl backdrop-blur-md dark:border-white/12 dark:bg-zinc-900/95 dark:text-zinc-100",
        className,
      )}
      style={{ top, left }}
    >
      {menuItems.map((item) => {
        const Icon = item.icon;
        return (
          <button
            type="button"
            role="menuitem"
            key={item.key}
            className={cn(
              "flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm outline-none transition-colors",
              "hover:bg-slate-900/5 focus:bg-slate-900/5 dark:hover:bg-white/10 dark:focus:bg-white/10",
              item.variant === "danger" &&
                "text-rose-600 hover:bg-rose-500/10 focus:bg-rose-500/10 dark:text-rose-400",
              item.className,
            )}
            onClick={() => {
              item.onSelect?.();
              onOpenChange(false);
            }}
          >
            {Icon && (
              <span style={item.iconColor ? { color: item.iconColor } : undefined}>
                <Icon className={cn(iconClassName)} />
              </span>
            )}
            <span className="flex-1 text-left">{item.label}</span>
          </button>
        );
      })}
    </div>,
    document.body,
  );
}

export interface NestedMenuItemComponentProps {
  item: NestedMenuItem;
  iconClassName?: string;
  showSubmenuArrow?: boolean;
  arrowIcon?: React.ComponentType<{ className?: string }>;
  onMouseEnter?: (e: React.MouseEvent<HTMLElement>) => void;
  onMouseLeave?: () => void;
  onCloseMenu?: () => void;
}

export function NestedMenuItemComponent({
  item,
  iconClassName = "h-4 w-4",
  showSubmenuArrow = true,
  arrowIcon: ArrowIcon = ChevronRight,
  onMouseEnter,
  onMouseLeave,
  onCloseMenu,
}: NestedMenuItemComponentProps) {
  const Icon = item.icon;

  return (
    <button
      type="button"
      role="menuitem"
      aria-haspopup={item.hasSubmenu ? "menu" : undefined}
      className={cn(
        "flex w-full items-center gap-2 rounded-lg px-3 py-2 text-sm outline-none transition-colors",
        "hover:bg-slate-900/5 focus:bg-slate-900/5 dark:hover:bg-white/10 dark:focus:bg-white/10",
        item.variant === "danger" &&
          "text-rose-600 hover:bg-rose-500/10 focus:bg-rose-500/10 dark:text-rose-400",
        item.className,
      )}
      onClick={(e) => {
        if (item.hasSubmenu) {
          onMouseEnter?.(e);
        } else {
          item.onSelect?.();
          onCloseMenu?.();
        }
      }}
      onMouseEnter={onMouseEnter}
      onMouseLeave={onMouseLeave}
    >
      {Icon && (
        <span style={item.iconColor ? { color: item.iconColor } : undefined}>
          <Icon className={cn(iconClassName)} />
        </span>
      )}
      <span className="flex-1 text-left">{item.label}</span>
      {item.hasSubmenu && showSubmenuArrow && (
        <ArrowIcon className="h-4 w-4 text-slate-400 dark:text-zinc-500" />
      )}
    </button>
  );
}

export interface NestedMenuSectionComponentProps extends NestedMenuSectionProps {
  iconClassName?: string;
  arrowIcon?: React.ComponentType<{ className?: string }>;
  onSubmenuHover?: (
    item: NestedMenuItem,
    e: React.MouseEvent<HTMLElement>,
  ) => void;
  onSubmenuLeave?: () => void;
  onCloseMenu?: () => void;
}

export function NestedMenuSection({
  title,
  items,
  showDivider = false,
  iconClassName = "h-4 w-4",
  arrowIcon,
  onSubmenuHover,
  onSubmenuLeave,
  onCloseMenu,
}: NestedMenuSectionComponentProps) {
  return (
    <div className="py-1">
      {title && (
        <div className="px-3 py-1.5 text-[11px] font-semibold tracking-wide text-slate-500 uppercase dark:text-zinc-400">
          {title}
        </div>
      )}
      {items.map((item) => (
        <React.Fragment key={item.key}>
          <NestedMenuItemComponent
            item={item}
            iconClassName={iconClassName}
            arrowIcon={arrowIcon}
            onMouseEnter={
              item.hasSubmenu ? (e) => onSubmenuHover?.(item, e) : undefined
            }
            onMouseLeave={item.hasSubmenu ? onSubmenuLeave : undefined}
            onCloseMenu={onCloseMenu}
          />
          {item.separator && (
            <div className="my-1 h-px bg-slate-900/10 dark:bg-white/10" />
          )}
        </React.Fragment>
      ))}
      {showDivider && (
        <div className="my-1 h-px bg-slate-900/10 dark:bg-white/10" />
      )}
    </div>
  );
}

export interface NestedMenuProps {
  sections: NestedMenuSectionProps[];
  trigger: React.ReactNode;
  iconClassName?: string;
  arrowIcon?: React.ComponentType<{ className?: string }>;
  side?: "top" | "right" | "bottom" | "left";
  align?: "start" | "center" | "end";
  sideOffset?: number;
  className?: string;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
}

export function NestedMenu({
  sections,
  trigger,
  iconClassName = "h-4 w-4",
  arrowIcon,
  side = "right",
  align = "start",
  sideOffset = 8,
  className,
  open: controlledOpen,
  onOpenChange,
}: NestedMenuProps) {
  const [internalOpen, setInternalOpen] = useState(false);
  const isControlled = controlledOpen !== undefined;
  const open = isControlled ? controlledOpen : internalOpen;

  const triggerWrapperRef = useRef<HTMLDivElement | null>(null);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const [menuCoords, setMenuCoords] = useState<{ top: number; left: number }>({
    top: 0,
    left: 0,
  });

  const [activeSubmenu, setActiveSubmenu] = useState<NestedMenuItem | null>(
    null,
  );
  const [submenuAnchor, setSubmenuAnchor] = useState<HTMLElement | null>(null);
  const submenuTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const handleOpenChange = useCallback(
    (newOpen: boolean) => {
      if (!isControlled) {
        setInternalOpen(newOpen);
      }
      onOpenChange?.(newOpen);
      if (!newOpen) {
        setActiveSubmenu(null);
        setSubmenuAnchor(null);
      }
    },
    [isControlled, onOpenChange],
  );

  const updateMenuPosition = useCallback(() => {
    const el = triggerWrapperRef.current;
    if (!el || typeof window === "undefined") return;

    const rect = el.getBoundingClientRect();
    let top = rect.bottom + sideOffset;
    let left = rect.left;

    if (side === "top") {
      top = Math.max(8, rect.top - 220 - sideOffset);
    } else if (side === "right") {
      top = rect.top;
      left = rect.right + sideOffset;
    } else if (side === "left") {
      top = rect.top;
      left = Math.max(8, rect.left - 220 - sideOffset);
    }

    if (align === "end") {
      left = Math.max(8, rect.right - 210);
    } else if (align === "center") {
      left = Math.max(8, rect.left + rect.width / 2 - 105);
    }

    left = Math.max(8, Math.min(window.innerWidth - 220, left));
    top = Math.max(8, Math.min(window.innerHeight - 120, top));

    setMenuCoords({ top, left });
  }, [align, side, sideOffset]);

  const handleSubmenuHover = (
    item: NestedMenuItem,
    e: React.MouseEvent<HTMLElement>,
  ) => {
    if (submenuTimeoutRef.current) {
      clearTimeout(submenuTimeoutRef.current);
      submenuTimeoutRef.current = null;
    }
    setActiveSubmenu(item);
    setSubmenuAnchor(e.currentTarget);
  };

  const handleSubmenuLeave = () => {
    submenuTimeoutRef.current = setTimeout(() => {
      setActiveSubmenu(null);
      setSubmenuAnchor(null);
    }, 220);
  };

  const handleSubmenuEnter = useCallback(() => {
    if (submenuTimeoutRef.current) {
      clearTimeout(submenuTimeoutRef.current);
      submenuTimeoutRef.current = null;
    }
  }, []);

  useEffect(() => {
    return () => {
      if (submenuTimeoutRef.current) {
        clearTimeout(submenuTimeoutRef.current);
      }
    };
  }, []);

  useEffect(() => {
    if (!open) return;

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        handleOpenChange(false);
      }
    };

    const handlePointerDown = (e: MouseEvent) => {
      const target = e.target as HTMLElement | null;
      if (!target) return;
      if (triggerWrapperRef.current?.contains(target)) return;
      if (menuRef.current?.contains(target)) return;
      if (target.closest("[data-nested-submenu='true']")) return;
      handleOpenChange(false);
    };

    window.addEventListener("keydown", handleKeyDown);
    document.addEventListener("mousedown", handlePointerDown);
    return () => {
      window.removeEventListener("keydown", handleKeyDown);
      document.removeEventListener("mousedown", handlePointerDown);
    };
  }, [open, handleOpenChange]);

  const toggleMenu = () => {
    const nextOpen = !open;
    if (nextOpen) {
      updateMenuPosition();
    }
    handleOpenChange(nextOpen);
  };

  return (
    <>
      <div
        ref={triggerWrapperRef}
        onClick={toggleMenu}
        className="inline-flex"
      >
        {trigger}
      </div>

      {open && typeof document !== "undefined"
        ? createPortal(
            <div
              ref={menuRef}
              role="menu"
              data-nested-menu="true"
              className={cn(
                "fixed z-50 min-w-[210px] overflow-hidden rounded-xl border border-slate-900/12 bg-white/95 px-2 py-1 text-slate-900 shadow-xl backdrop-blur-md dark:border-white/12 dark:bg-zinc-900/95 dark:text-zinc-100",
                className,
              )}
              style={{ top: menuCoords.top, left: menuCoords.left }}
            >
              {sections.map((section, index) => (
                <NestedMenuSection
                  key={section.title || `section-${index}`}
                  {...section}
                  iconClassName={iconClassName}
                  arrowIcon={arrowIcon}
                  onSubmenuHover={handleSubmenuHover}
                  onSubmenuLeave={handleSubmenuLeave}
                  onCloseMenu={() => handleOpenChange(false)}
                />
              ))}
            </div>,
            document.body,
          )
        : null}

      {activeSubmenu?.submenuItems && (
        <NestedMenuTooltip
          isOpen={!!activeSubmenu}
          onOpenChange={(isSubOpen) => {
            if (!isSubOpen) {
              setActiveSubmenu(null);
              setSubmenuAnchor(null);
            }
          }}
          itemRef={submenuAnchor}
          menuItems={activeSubmenu.submenuItems}
          iconClassName={iconClassName}
          onMouseEnter={handleSubmenuEnter}
          onMouseLeave={handleSubmenuLeave}
        />
      )}
    </>
  );
}

export default NestedMenu;
