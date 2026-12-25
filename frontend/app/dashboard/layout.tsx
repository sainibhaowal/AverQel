"use client";

import { useState, useEffect, useRef, useMemo, useCallback } from "react";
import Link from "next/link";
import Image from "next/image";
import { usePathname, useRouter } from "next/navigation";
import { motion, AnimatePresence } from "framer-motion";
import {
  LayoutDashboard,
  FileText,
  ShieldAlert,
  Settings as SettingsIcon,
  ChevronLeft,
  ChevronRight,
  LogOut,
  Menu,
  User,
  Activity,
  LifeBuoy,
  Sparkles,
  Trash2,
  Cable,
  X,
  ScrollText,
  Flag,
  CheckSquare,
  Sun,
  Brain,
  Mail,
  Bookmark,
  BookOpen,
  Zap,
  Clock,
} from "lucide-react";

import { useAuth } from "@/providers/AuthContext";
import { useTheme } from "@/providers/ThemeContext";
import AuthGuard from "@/components/layout/AuthGuard";
import NotificationCenter from "@/components/layout/NotificationCenter";
import AverQelLogo from "@/components/brand/AverQelLogo";
import AverQelLoading from "@/components/ui/AverQelLoading";
import DeepSpaceMark from "@/components/brand/DeepSpaceMark";
import QelConnectMark from "@/components/brand/QelConnectMark";
import QueryMark from "@/components/brand/QueryMark";
import AccountProfileMenu from "@/components/profile/AccountProfileMenu";
import WelcomeFlow from "@/components/onboarding/WelcomeFlow";
import { APP_VERSION_LABEL } from "@/lib/release";
import Breadcrumbs from "@/components/ui/Breadcrumbs";
import SystemStatus from "@/components/dashboard/SystemStatus";
import ThemeModeIcon from "@/components/layout/ThemeModeIcon";
import BetaNoticeBanner from "@/components/dashboard/BetaNoticeBanner";
import { hasAdminRole, hasNamedRole } from "@/lib/roles";
import DisabledOverlay from "@/components/auth/DisabledOverlay";
import CodexRuntimeBridge from "@/components/providers/CodexRuntimeBridge";
import { VoiceAssistantProvider } from "@/providers/VoiceAssistantContext";
import { AevoraGlobalFloatingPill } from "@/app/dashboard/aevora/_components/AevoraGlobalFloatingPill";
import { AutomationAnnouncer } from "@/features/automations";

type NavLeaf = {
  name: string;
  href: string;
  icon: React.ReactNode;
  exact?: boolean;
  isHeader?: false;
  admin?: boolean;
  requiresRole?: "collection_moderator";
};
type NavHeader = {
  name: string;
  href: string;
  isHeader: true;
  admin?: boolean;
  staff?: boolean;
  items: NavLeaf[];
};
type NavItem = NavLeaf | NavHeader;

const BASE_NAV_ITEMS: NavItem[] = [
  { name: "Dashboard", href: "/dashboard", icon: <LayoutDashboard size={18} />, exact: true },
  { name: "Documents Hub", href: "/dashboard/documents", icon: <FileText size={18} /> },
  { name: "Query", href: "/dashboard/query", icon: <QueryMark size={20} /> },
  {
    name: "Qel Connect",
    href: "/dashboard/collections",
    icon: <QelConnectMark size={20} />,
  },
  { name: "MCP Servers", href: "/dashboard/mcp", icon: <Cable size={18} /> },
  {
    name: "DeepSpace",
    href: "/dashboard/deepspace",
    icon: (
      <DeepSpaceMark
        size={18}
        visualScale={1.3}
        source="/DeepSpace Logo/DeepSpace_Logo_Only_NoBlack_Exact.svg"
      />
    ),
  },
  {
    name: "Automations",
    href: "/dashboard/automations",
    icon: <Clock size={18} />,
  },
  {
    name: "Aevora",
    href: "/dashboard/aevora",
    icon: (
      <Image
        src="/aevora/logo.png"
        alt=""
        width={18}
        height={18}
        className="aevora-nav-orb shrink-0 object-contain"
      />
    ),
  },
  {
    name: "Workspace",
    href: "#",
    isHeader: true,
    items: [
      { name: "Todos", href: "/dashboard/todos", icon: <CheckSquare size={18} /> },
      { name: "Daily Briefing", href: "/dashboard/briefing", icon: <Sun size={18} /> },
      { name: "Memory", href: "/dashboard/memory", icon: <Brain size={18} /> },
      { name: "Inbox & Calendar", href: "/dashboard/inbox", icon: <Mail size={18} /> },
      { name: "Personas", href: "/dashboard/personas", icon: <Sparkles size={18} /> },
      { name: "Skills", href: "/dashboard/skills", icon: <BookOpen size={18} /> },
      { name: "Pinned Items", href: "/dashboard/pins", icon: <Bookmark size={18} /> },
      { name: "Quick Spotlight", href: "/dashboard/quick-ask", icon: <Zap size={18} /> },
    ],
  },

  {
    name: "Admin",
    href: "#",
    isHeader: true,
    admin: true,
    items: [
      {
        name: "Users",
        href: "/dashboard/admin/users",
        icon: <User size={18} />,
      },
      { name: "Audit Logs", href: "/dashboard/admin/audit-logs", icon: <ScrollText size={18} /> },
      {
        name: "Support Management",
        href: "/dashboard/admin/support",
        icon: <LifeBuoy size={18} />,
      },
      {
        name: "Feedback Management",
        href: "/dashboard/admin/feedback",
        icon: <Sparkles size={18} />,
      },
      { name: "Data Deletion", href: "/dashboard/admin/deletion", icon: <Trash2 size={18} /> },

      { name: "System Metrics", href: "/dashboard/admin/metrics", icon: <Activity size={18} /> },
    ],
  },
  {
    name: "Staff Tools",
    href: "#",
    isHeader: true,
    staff: true,
    items: [
      {
        name: "Qel Connect Moderation",
        href: "/dashboard/admin/collections/moderation",
        icon: <Flag size={18} />,
        requiresRole: "collection_moderator",
      },
    ],
  },
  {
    name: "Settings",
    href: "#",
    isHeader: true,
    items: [
      { name: "Global Settings", href: "/dashboard/settings", icon: <SettingsIcon size={18} /> },
      { name: "Support | Help", href: "/dashboard/support", icon: <LifeBuoy size={18} /> },
      { name: "Share Feedback", href: "/dashboard/feedback", icon: <Sparkles size={18} /> },
    ],
  },
];

function DashboardNavLink({
  item,
  pathname,
  sidebarOpen,
  isMobile,
  onClick,
}: {
  item: NavLeaf;
  pathname: string;
  sidebarOpen: boolean;
  isMobile: boolean;
  onClick?: () => void;
}) {
  const hasHeavyRouteStyles =
    item.href === "/dashboard/documents" ||
    item.href === "/dashboard/briefing" ||
    item.href === "/dashboard/query" ||
    item.href === "/dashboard/deepspace" ||
    item.href === "/dashboard/aevora";
  const isActive = item.exact
    ? pathname === item.href
    : pathname.startsWith(item.href) && (item.href !== "/dashboard" || pathname === "/dashboard");
  const isExpanded = sidebarOpen || isMobile;
  const className = [
    "group sweeping-light-btn relative flex h-11 items-center overflow-hidden rounded-xl transition-all duration-200",
    isActive
      ? "text-primary shadow-sm"
      : "text-foreground/60 hover:bg-foreground/[0.04] hover:text-foreground",
    !sidebarOpen && !isMobile ? "justify-center px-0" : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <Link
      href={item.href}
      prefetch={hasHeavyRouteStyles ? false : undefined}
      data-active={isActive}
      onClick={onClick}
      className={className}
    >
      <motion.div
        className={`relative z-10 flex h-full w-full items-center ${!sidebarOpen && !isMobile ? "justify-center gap-0 px-0" : "gap-3 px-3"}`}
        whileTap={{ scale: 0.96 }}
        transition={{ type: "spring", stiffness: 450, damping: 26 }}
      >
        {isActive && (
          <motion.div
            layoutId="active-nav-indicator"
            className={`bg-primary absolute left-0 rounded-r-full ${!sidebarOpen && !isMobile ? "h-6 w-[3px]" : "h-5 w-[3px]"}`}
            transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
          />
        )}
        <div
          className={`shrink-0 transition-transform duration-200 ${isActive ? "scale-110" : "group-hover:scale-110"}`}
        >
          {item.icon}
        </div>
        <motion.span
          initial={false}
          animate={{ maxWidth: isExpanded ? 180 : 0, opacity: isExpanded ? 1 : 0 }}
          transition={{ duration: 0.16, ease: [0.22, 1, 0.36, 1] }}
          className={`block truncate overflow-hidden text-sm font-bold tracking-tight whitespace-nowrap ${isActive ? "" : "font-medium"}`}
          aria-hidden={!isExpanded}
        >
          {item.name}
        </motion.span>
      </motion.div>
      {isActive && (
        <motion.div
          layoutId="active-nav-pill"
          className="bg-primary/10 absolute inset-0 z-0 rounded-xl"
          transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
        />
      )}
    </Link>
  );
}

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const { user, logout, loading: authLoading, userDisabled } = useAuth();
  const { theme, toggleTheme } = useTheme();
  const pathname = usePathname();
  const router = useRouter();
  const [sidebarOpen, setSidebarOpen] = useState(true);

  const openQuickSpotlight = useCallback(() => {
    const toggleQuickPopup = window.electron?.toggleQuickPopup;
    if (typeof toggleQuickPopup === "function") {
      void toggleQuickPopup();
      return;
    }
    router.push("/dashboard/quick-ask");
  }, [router]);

  useEffect(() => {
    function handleSpotlightShortcut(event: KeyboardEvent) {
      if ((event.ctrlKey || event.metaKey) && event.shiftKey && event.code === "Space") {
        event.preventDefault();
        openQuickSpotlight();
      }
    }
    window.addEventListener("keydown", handleSpotlightShortcut);
    return () => window.removeEventListener("keydown", handleSpotlightShortcut);
  }, [openQuickSpotlight]);
  const [isMobile, setIsMobile] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const navContainerRef = useRef<HTMLDivElement>(null);
  const mainContentRef = useRef<HTMLDivElement>(null);

  const isAdminRoute = pathname.startsWith("/dashboard/admin");
  const isQueryRoute = pathname === "/dashboard/query";
  const isDeepSpaceRoute =
    pathname === "/dashboard/deepspace" || pathname.startsWith("/dashboard/deepspace/");
  const isAevoraRoute =
    pathname === "/dashboard/aevora" || pathname.startsWith("/dashboard/aevora/");
  const isCollectionsRoute =
    pathname === "/dashboard/collections" || pathname.startsWith("/dashboard/collections/");
  const isFullHeightRoute = isQueryRoute || isDeepSpaceRoute || isCollectionsRoute || isAevoraRoute;
  const isProvidersSettingsRoute = pathname === "/dashboard/settings/providers";
  const fillsAvailableHeight = isFullHeightRoute || isProvidersSettingsRoute;
  const hasAdminAccess = user ? hasAdminRole(user.roles) : false;
  const hasModerationAccess = user ? hasNamedRole(user.roles, "collection_moderator") : false;
  const isFeedbackStaffPage = pathname.startsWith("/dashboard/admin/feedback");
  const isModeratorStaffPage = pathname.startsWith("/dashboard/admin/collections/moderation");
  const isSupportStaffPage = pathname.startsWith("/dashboard/admin/support");
  const canAccessStaffPage =
    (isFeedbackStaffPage && hasAdminAccess) ||
    (isModeratorStaffPage && hasModerationAccess) ||
    (isSupportStaffPage && hasAdminAccess);

  const navItems = useMemo(() => {
    const items = BASE_NAV_ITEMS.flatMap((item): NavItem[] => {
      if (item.admin && !hasAdminAccess) return [];
      if ("isHeader" in item && item.isHeader && item.staff) {
        const visibleItems = item.items.filter(
          (sub) => !sub.requiresRole || hasNamedRole(user?.roles, sub.requiresRole),
        );
        return visibleItems.length ? [{ ...item, items: visibleItems }] : [];
      }
      return [item];
    });
    return items;
  }, [hasAdminAccess, user]);

  useEffect(() => {
    const handleResize = () => {
      const mobile = window.innerWidth < 1024;
      setIsMobile(mobile);
      if (mobile) {
        setSidebarOpen(false);
      } else {
        setSidebarOpen(true);
        setMobileMenuOpen(false);
      }
    };
    handleResize();
    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, []);

  useEffect(() => {
    document.documentElement.toggleAttribute("data-dashboard-nav-open", isMobile && mobileMenuOpen);

    return () => {
      document.documentElement.removeAttribute("data-dashboard-nav-open");
    };
  }, [isMobile, mobileMenuOpen]);

  const shouldShowDisabledOverlay = userDisabled;

  if (authLoading) return <AverQelLoading label="Preparing workspace" size="page" />;


  const renderSidebarContent = () => (
    <>
      <div className="relative flex h-18 items-center justify-center px-4 pt-2">
        <div
          className={
            sidebarOpen || isMobile
              ? "dashboard-sidebar-brand-lockup dashboard-sidebar-brand-lockup--expanded"
              : "dashboard-sidebar-brand-lockup"
          }
        >
          <AverQelLogo
            size="footer"
            iconSrc="/AverQel%20Logo/AverQel_Icon.svg"
            showWordmark={sidebarOpen || isMobile}
            disableAnimation
          />
        </div>
        {(sidebarOpen || isMobile) && isMobile && (
          <button
            onClick={() => setMobileMenuOpen(false)}
            className="text-muted-foreground hover:text-foreground absolute top-1/2 right-4 -translate-y-1/2 transition-colors"
          >
            <X size={20} />
          </button>
        )}
      </div>
      <nav
        ref={navContainerRef}
        className="relative flex-1 space-y-2 overflow-x-hidden overflow-y-auto p-3 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
      >
        {navItems.map((item, idx) => {
          if (item.admin && !hasAdminAccess) return null;

          if (item.isHeader) {
            return (
              <div key={`header-${idx}`} className="pt-4 pb-1">
                {(sidebarOpen || isMobile) && (
                  <p className="text-muted-foreground mb-1.5 px-3 text-[10px] font-black tracking-[0.22em] uppercase">
                    {item.name}
                  </p>
                )}
                <div className="space-y-1">
                  {item.items
                    .filter(
                      (sub) =>
                        (!sub.admin || hasAdminAccess) &&
                        (!sub.requiresRole || hasNamedRole(user?.roles, sub.requiresRole)),
                    )
                    .map((subItem) => (
                      <DashboardNavLink
                        key={subItem.href}
                        item={subItem}
                        pathname={pathname}
                        sidebarOpen={sidebarOpen}
                        isMobile={isMobile}
                        onClick={() => isMobile && setMobileMenuOpen(false)}
                      />
                    ))}
                </div>
              </div>
            );
          }

          return (
            <DashboardNavLink
              key={item.href}
              item={item as NavLeaf}
              pathname={pathname}
              sidebarOpen={sidebarOpen}
              isMobile={isMobile}
              onClick={() => isMobile && setMobileMenuOpen(false)}
            />
          );
        })}
      </nav>

      {!isMobile && (
        <div
          className={`space-y-2 p-3 ${pathname === "/dashboard/query" ? "" : "border-glass-border border-t"}`}
        >
          <motion.button
            onClick={() => setSidebarOpen((prev) => !prev)}
            className={`sidebar-collapse-control ui-btn btn-ghost sweeping-light-btn h-12 ${sidebarOpen ? "w-full justify-start gap-2 px-4" : "border-glass-border bg-surface-1/40 w-full justify-center rounded-2xl shadow-xl"}`}
            aria-label={sidebarOpen ? "Collapse sidebar" : "Expand sidebar"}
            whileTap={{ scale: 0.98 }}
          >
            <motion.span
              initial={false}
              animate={{ rotate: sidebarOpen ? 0 : 180 }}
              transition={{ duration: 0.16, ease: [0.22, 1, 0.36, 1] }}
            >
              {sidebarOpen ? <ChevronLeft size={18} /> : <ChevronRight size={18} />}
            </motion.span>
            <motion.span
              initial={false}
              animate={{
                maxWidth: sidebarOpen ? 100 : 0,
                opacity: sidebarOpen ? 1 : 0,
              }}
              transition={{ duration: 0.16, ease: [0.22, 1, 0.36, 1] }}
              className="block overflow-hidden text-sm font-bold whitespace-nowrap"
              aria-hidden={!sidebarOpen}
            >
              Collapse
            </motion.span>
          </motion.button>
          <motion.div
            initial={false}
            animate={{
              height: sidebarOpen ? "auto" : 0,
              opacity: sidebarOpen ? 1 : 0,
              scale: sidebarOpen ? 1 : 0.96,
            }}
            transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
            className="overflow-hidden"
            aria-hidden={!sidebarOpen}
          >
            <div className="bg-primary/5 border-primary/10 text-primary/70 flex items-center justify-center rounded-lg border px-2 py-1 text-[10px] font-bold tracking-[0.14em] whitespace-nowrap uppercase">
              {APP_VERSION_LABEL}
              {process.env.NEXT_PUBLIC_GIT_SHA && process.env.NEXT_PUBLIC_GIT_SHA !== "unknown"
                ? ` • ${String(process.env.NEXT_PUBLIC_GIT_SHA).slice(0, 7)}`
                : ""}
            </div>
          </motion.div>
        </div>
      )}
    </>
  );

  const renderRestrictedContent = (options: { title: string; body: string; chip: string }) => (
    <div className="mx-auto max-w-3xl space-y-6 px-2 py-8">
      <div className="theme-panel rounded-[1.5rem] p-8">
        <div className="theme-accent-pill inline-flex items-center gap-2 rounded-lg px-3 py-1 text-[10px] font-semibold tracking-[0.2em] uppercase">
          <ShieldAlert size={12} />

          {options.chip}
        </div>
        <h1 className="text-foreground mt-5 text-3xl font-semibold tracking-tight">
          {options.title}
        </h1>
        <p className="text-muted-foreground mt-3 max-w-2xl text-sm leading-7">{options.body}</p>
      </div>
    </div>
  );

  return (
    <AuthGuard>
      <VoiceAssistantProvider>
      <CodexRuntimeBridge />
      <div className="app-shell-grid text-foreground flex h-[100svh] overflow-hidden font-sans">
        {/* CSS owns the responsive boundary so the desktop rail never enters
         * the mobile flex layout during hydration or a breakpoint transition. */}
        <motion.aside
          initial={false}
          animate={{ width: sidebarOpen ? 256 : 84 }}
          transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
          className="dashboard-sidebar-shell card-elevated relative z-20 my-4 mr-3 ml-4 hidden h-[calc(100svh-2rem)] flex-col overflow-hidden rounded-l-xl rounded-r-2xl border-r-0 lg:flex"
        >
          {renderSidebarContent()}
        </motion.aside>

        <AnimatePresence>
          {mobileMenuOpen && (
            <>
              <motion.div
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                onClick={() => setMobileMenuOpen(false)}
                className="dashboard-mobile-nav-backdrop bg-background/80 fixed inset-0 z-40"
              />
              <motion.aside
                initial={{ x: -320 }}
                animate={{ x: 0 }}
                exit={{ x: -320 }}
                transition={{ type: "tween", duration: 0.22, ease: "easeOut" }}
                className="dashboard-mobile-nav card-elevated fixed top-2 bottom-2 left-2 z-50 flex w-[min(18rem,calc(100vw-1rem))] max-w-[calc(100vw-1rem)] min-w-0 flex-col overflow-hidden rounded-2xl border lg:hidden"
              >
                {renderSidebarContent()}
              </motion.aside>
            </>
          )}
        </AnimatePresence>

        <div className="relative mx-2 my-2 flex h-[calc(100svh-1rem)] min-w-0 flex-1 flex-col overflow-hidden sm:my-4 sm:h-[calc(100svh-2rem)] lg:mr-3 lg:ml-0">
          <header className="border-glass-border bg-glass-bg/75 relative z-20 flex min-h-16 flex-nowrap items-center justify-between gap-3 overflow-visible rounded-2xl border px-3 py-3 backdrop-blur-md sm:backdrop-blur-xl md:min-h-18 md:px-6">
            <div className="relative z-10 flex min-w-0 flex-nowrap items-center gap-3">
              {isMobile && (
                <button
                  onClick={() => setMobileMenuOpen(true)}
                  className="border-glass-border bg-muted text-muted-foreground hover:text-foreground inline-flex h-10 w-10 items-center justify-center rounded-xl border transition-all active:scale-95"
                  aria-label="Open menu"
                >
                  <Menu size={20} />
                </button>
              )}

              <div className="hidden min-w-0 flex-col gap-0.5 sm:flex">
                <Breadcrumbs />
              </div>
            </div>

            {/* Center portal target for DeepSpace layout controls */}
            <div
              id="header-layout-controls"
              className="mx-1 flex flex-1 items-center justify-center gap-2 sm:mx-4"
            />

            <div className="relative z-10 flex items-center justify-end gap-1.5 md:gap-3">
              <div className="hidden sm:block">
                <SystemStatus />
              </div>
              <button
                type="button"
                onClick={openQuickSpotlight}
                data-tooltip="Quick Spotlight (Ctrl/Cmd+Shift+Space)"
                className={`ui-tooltip bg-muted border-glass-border text-muted-foreground hover:text-foreground inline-flex h-9 w-9 items-center justify-center rounded-xl border transition-all hover:-translate-y-0.5 hover:shadow-md ${isDeepSpaceRoute ? "hidden sm:inline-flex" : ""}`}
                aria-label="Open Quick Spotlight"
              >
                <Zap size={16} />
              </button>
              <NotificationCenter />

              <button
                onClick={(event) => {
                  const bounds = event.currentTarget.getBoundingClientRect();
                  toggleTheme({
                    x: bounds.left + bounds.width / 2,
                    y: bounds.top + bounds.height / 2,
                  });
                }}
                data-tooltip={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
                className={`ui-tooltip bg-muted border-glass-border text-muted-foreground hover:text-foreground inline-flex h-9 w-9 items-center justify-center rounded-xl border transition-all hover:-translate-y-0.5 hover:shadow-md ${isDeepSpaceRoute ? "hidden sm:inline-flex" : ""}`}
                aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} mode`}
              >
                <ThemeModeIcon theme={theme} />
              </button>

              <div className="bg-glass-border hidden h-5 w-px sm:block" />

              <div className={isDeepSpaceRoute ? "hidden sm:block" : "block"}>
                <AccountProfileMenu />
              </div>

              <button
                onClick={logout}
                data-tooltip="Logout"
                className={`ui-tooltip bg-muted border-glass-border text-muted-foreground inline-flex h-9 items-center gap-2 rounded-xl border px-3 text-sm transition-all hover:-translate-y-0.5 hover:border-red-500/40 hover:text-red-500 hover:shadow-md ${isDeepSpaceRoute ? "hidden sm:inline-flex" : ""}`}
                aria-label="Logout"
              >
                <LogOut size={15} />
                <span className="hidden font-bold lg:inline">Logout</span>
              </button>
            </div>
          </header>

          <main
            ref={mainContentRef}
            className={`dashboard-main-surface min-h-0 flex-1 overflow-x-hidden ${
              fillsAvailableHeight && !isMobile
                ? "overflow-y-hidden"
                : "overflow-y-auto"
            } ${isProvidersSettingsRoute ? "scrollbar-hide" : ""} ${
              isQueryRoute || isDeepSpaceRoute || isAevoraRoute
                ? "px-0 pt-3 pb-0 sm:pt-4"
                : "px-3 pt-3 pb-4 sm:px-6 sm:pt-4"
            }`}
          >
            <div
              className={fillsAvailableHeight ? "flex h-full min-h-0 w-full flex-col" : "w-full"}
            >
              {!isFullHeightRoute && <BetaNoticeBanner />}
              {(isAdminRoute && !hasAdminAccess && !canAccessStaffPage) ||
              ((isFeedbackStaffPage || isModeratorStaffPage || isSupportStaffPage) &&
                !canAccessStaffPage) ? (
                renderRestrictedContent({
                  title: "Admin Console Restricted",
                  body: "This area is reserved for admins. Normal users can continue using documents, Query, Qel Connect, profile, and trust/privacy settings.",
                  chip: "Admin Only",
                })
              ) : isProvidersSettingsRoute ? (
                <div className="flex min-h-0 flex-1 flex-col">{children}</div>
              ) : (
                children
              )}
            </div>
          </main>
        </div>
        <DisabledOverlay isVisible={shouldShowDisabledOverlay} />
        <WelcomeFlow />
        <AevoraGlobalFloatingPill isAevoraRoute={pathname.startsWith("/dashboard/aevora")} />
        <AutomationAnnouncer />
      </div>
      </VoiceAssistantProvider>
    </AuthGuard>
  );
}
