import type { ReactNode } from "react";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, vi } from "vitest";

import DashboardLayout from "@/app/dashboard/layout";

const routerState = vi.hoisted(() => ({ pathname: "/dashboard/settings/providers" }));
const authState = vi.hoisted(() => ({
  user: { email: "provider-layout@example.test", roles: ["admin"] as string[] },
}));

afterEach(() => {
  cleanup();
  routerState.pathname = "/dashboard/settings/providers";
  authState.user = { email: "provider-layout@example.test", roles: ["admin"] };
});

vi.mock("next/navigation", () => ({
  usePathname: () => routerState.pathname,
  useRouter: () => ({ push: vi.fn() }),
}));

vi.mock("next/link", () => ({
  default: ({ href, children, prefetch }: { href: string; children: ReactNode; prefetch?: boolean }) => (
    <a href={href} data-prefetch={prefetch === undefined ? "default" : String(prefetch)}>
      {children}
    </a>
  ),
}));

vi.mock("@/app/context/AuthContext", () => ({
  useAuth: () => ({
    user: authState.user,
    logout: vi.fn(),
    loading: false,
    userDisabled: false,
  }),
}));

vi.mock("@/app/context/ThemeContext", () => ({
  useTheme: () => ({ theme: "dark", toggleTheme: vi.fn() }),
}));

vi.mock("@/components/layout/AuthGuard", () => ({
  default: ({ children }: { children: ReactNode }) => <>{children}</>,
}));

vi.mock("@/components/dashboard/SystemStatus", () => ({ default: () => null }));
vi.mock("@/components/layout/NotificationCenter", () => ({ default: () => null }));
vi.mock("@/components/ui/AverQelLogo", () => ({
  default: (props: {
    size?: string;
    iconSrc?: string;
    showWordmark?: boolean;
    animateWordmark?: boolean;
    wordmarkVisible?: boolean;
  }) => (
    <span
      data-testid="averqel-nav-logo"
      data-size={props.size}
      data-icon-src={props.iconSrc}
      data-show-wordmark={String(props.showWordmark)}
      data-animate-wordmark={String(props.animateWordmark)}
      data-wordmark-visible={String(props.wordmarkVisible)}
    />
  ),
}));
vi.mock("@/components/ui/Breadcrumbs", () => ({ default: () => null }));
vi.mock("@/components/dashboard/BetaNoticeBanner", () => ({
  default: () => <div data-testid="beta-notice" />,
}));
vi.mock("@/components/auth/DisabledOverlay", () => ({ default: () => null }));
vi.mock("@/components/providers/CodexRuntimeBridge", () => ({ default: () => null }));

describe("dashboard provider route layout", () => {
  it("does not prefetch heavy assistant routes from the persistent sidebar", () => {
    render(
      <DashboardLayout>
        <div data-testid="provider-route-content" />
      </DashboardLayout>,
    );

    for (const href of [
      "/dashboard/documents",
      "/dashboard/briefing",
      "/dashboard/query",
      "/dashboard/deepspace",
      "/dashboard/aevora",
    ]) {
      expect(document.querySelector(`a[href="${href}"]`)).toHaveAttribute("data-prefetch", "false");
    }
  });

  it("uses the existing Aevora logo asset in the sidebar navigation", () => {
    const { container } = render(
      <DashboardLayout>
        <div data-testid="provider-route-content" />
      </DashboardLayout>,
    );

    expect(container.innerHTML).toContain("logo.png");
  });

  it("keeps the MCP marketplace vertically scrollable on desktop", () => {
    const previousWidth = window.innerWidth;
    Object.defineProperty(window, "innerWidth", { configurable: true, value: 1440 });
    routerState.pathname = "/dashboard/mcp";

    try {
      render(
        <DashboardLayout>
          <div data-testid="mcp-marketplace-content" />
        </DashboardLayout>,
      );

      const main = screen.getByRole("main");
      expect(main).toHaveClass("overflow-y-auto");
      expect(main).not.toHaveClass("overflow-y-hidden", "lg:overflow-y-hidden");
    } finally {
      Object.defineProperty(window, "innerWidth", {
        configurable: true,
        value: previousWidth,
      });
    }
  });

  it("bounds provider settings to the workspace while retaining the beta banner", () => {
    const previousWidth = window.innerWidth;
    Object.defineProperty(window, "innerWidth", { configurable: true, value: 1440 });

    try {
      render(
        <DashboardLayout>
          <div data-testid="provider-route-content" />
        </DashboardLayout>,
      );

      expect(screen.getByRole("main")).toHaveClass("overflow-y-hidden");
      expect(screen.getByTestId("beta-notice")).toBeInTheDocument();
      const navLogo = screen.getByTestId("averqel-nav-logo");
      expect(navLogo).toHaveAttribute("data-size", "footer");
      expect(navLogo).toHaveAttribute("data-icon-src", "/AverQel%20Logo/AverQel_Icon.svg");
      expect(navLogo).toHaveAttribute("data-show-wordmark", "true");
      expect(navLogo.parentElement).toHaveClass(
        "dashboard-sidebar-brand-lockup",
        "dashboard-sidebar-brand-lockup--expanded",
      );
      expect(navLogo.parentElement?.parentElement).toHaveClass("justify-center");

      const routeContent = screen.getByTestId("provider-route-content");
      expect(routeContent.parentElement).toHaveClass("flex", "min-h-0", "flex-1", "flex-col");
      expect(routeContent.parentElement?.parentElement).toHaveClass(
        "h-full",
        "min-h-0",
        "flex-col",
      );
    } finally {
      Object.defineProperty(window, "innerWidth", {
        configurable: true,
        value: previousWidth,
      });
    }
  });

  it("centers the logo on the collapsed desktop sidebar rail", () => {
    const previousWidth = window.innerWidth;
    Object.defineProperty(window, "innerWidth", { configurable: true, value: 1280 });

    try {
      render(
        <DashboardLayout>
          <div data-testid="provider-route-content" />
        </DashboardLayout>,
      );

      fireEvent.click(screen.getByRole("button", { name: "Collapse sidebar" }));

      const navLogo = screen.getByTestId("averqel-nav-logo");
      expect(navLogo).toHaveAttribute("data-icon-src", "/AverQel%20Logo/AverQel_Icon.svg");
      expect(navLogo).toHaveAttribute("data-show-wordmark", "false");
      expect(navLogo.parentElement).toHaveClass("dashboard-sidebar-brand-lockup");
      expect(navLogo.parentElement).not.toHaveClass("dashboard-sidebar-brand-lockup--expanded");
      expect(navLogo.parentElement?.parentElement).toHaveClass("justify-center");
    } finally {
      Object.defineProperty(window, "innerWidth", {
        configurable: true,
        value: previousWidth,
      });
    }
  });

  it("uses the centered AverQel lockup in the mobile dashboard drawer", () => {
    const previousWidth = window.innerWidth;
    Object.defineProperty(window, "innerWidth", { configurable: true, value: 390 });

    try {
      render(
        <DashboardLayout>
          <div data-testid="provider-route-content" />
        </DashboardLayout>,
      );

      fireEvent.click(screen.getByRole("button", { name: "Open menu" }));

      const mobileDrawer = screen
        .getAllByRole("complementary")
        .find((element) => element.classList.contains("dashboard-mobile-nav"));
      expect(mobileDrawer).toBeDefined();
      if (!mobileDrawer) throw new Error("Mobile drawer was not rendered");
      const navLogo = within(mobileDrawer).getByTestId("averqel-nav-logo");
      expect(navLogo).toHaveAttribute("data-icon-src", "/AverQel%20Logo/AverQel_Icon.svg");
      expect(navLogo).toHaveAttribute("data-show-wordmark", "true");
      expect(navLogo.parentElement).toHaveClass(
        "dashboard-sidebar-brand-lockup",
        "dashboard-sidebar-brand-lockup--expanded",
      );
      expect(navLogo.parentElement?.parentElement).toHaveClass("justify-center");
      expect(mobileDrawer).toHaveClass(
        "dashboard-mobile-nav",
        "fixed",
        "top-2",
        "bottom-2",
        "left-2",
        "lg:hidden",
      );
      expect(mobileDrawer).not.toHaveClass("flex-1");
      expect(document.querySelector(".dashboard-mobile-nav-backdrop")).toBeTruthy();
      expect(within(mobileDrawer).getByRole("link", { name: "Dashboard" })).toBeVisible();
      expect(within(mobileDrawer).getByRole("link", { name: "DeepSpace" })).toBeVisible();
    } finally {
      Object.defineProperty(window, "innerWidth", {
        configurable: true,
        value: previousWidth,
      });
    }
  });

  it("keeps legacy feedback managers out of the admin feedback queue", () => {
    authState.user = {
      email: "legacy-feedback-manager@example.test",
      roles: ["feedback_manager"],
    };
    routerState.pathname = "/dashboard/admin/feedback";

    render(
      <DashboardLayout>
        <div data-testid="feedback-route-content" />
      </DashboardLayout>,
    );

    expect(screen.getByRole("heading", { name: "Admin Console Restricted" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "Feedback Management" })).not.toBeInTheDocument();
  });
});
