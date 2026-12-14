import type { Metadata } from "next";
import "./globals.css";
import { AuthProvider } from "./context/AuthContext";
import { ThemeProvider } from "./context/ThemeContext";
import ToastProvider from "@/components/layout/ToastProvider";
import CursorSweepProvider from "@/components/layout/CursorSweepProvider";
import { BRAND_NAME } from "@/lib/brand";
import AverQelDialogHost from "@/components/ui/AverQelDialogHost";
import AppTooltipLayer from "@/components/ui/AppTooltipLayer";
import { Geist } from "next/font/google";
import { cn } from "@/lib/utils";

const geist = Geist({subsets:['latin'],variable:'--font-sans'});

const PRODUCT_SUMMARY =
  "AI workspace for documents, grounded answers, voice, and everyday productivity";
const PRODUCT_DESCRIPTION =
  "AverQel is an AI workspace for document management and multilingual search, source-grounded questions with rich cited answers, DeepSpace conversations and agent workflows, the Aevora voice assistant, and workspace productivity — persistent todos, daily briefings, explicit memory, mail and calendar triage, personas, and pins. It also includes configurable local and hosted model providers, approved connected apps, Qel Connect shared spaces and messaging, feedback and support, and tenant-aware security and administration. Provider and app integrations require configuration; Qel Connect is experimental beta.";

export const metadata: Metadata = {
  metadataBase: new URL("https://averqel.com"),
  title: `${BRAND_NAME} — Intelligence. All you need.`,
  description: PRODUCT_DESCRIPTION,
  keywords: [
    "document management",
    "source-cited answers",
    "multilingual document search",
    "AI conversations",
    "AI voice assistant",
    "workspace productivity",
    "daily briefing",
    "task management",
    "shared workspaces",
    "AI models",
    "connected tools",
  ],
  openGraph: {
    title: `${BRAND_NAME} - ${PRODUCT_SUMMARY}`,
    description: PRODUCT_DESCRIPTION,
    type: "website",
    url: "https://averqel.com",
    siteName: BRAND_NAME,
    images: [{ url: "/AverQel%20Logo/AverQel_Icon.svg", alt: BRAND_NAME }],
  },
  twitter: {
    card: "summary",
    title: `${BRAND_NAME} - ${PRODUCT_SUMMARY}`,
    description: PRODUCT_DESCRIPTION,
    images: ["/AverQel%20Logo/AverQel_Icon.svg"],
  },
  icons: {
    icon: "/AverQel%20Logo/AverQel_Icon.svg",
    shortcut: "/AverQel%20Logo/AverQel_Icon.svg",
    apple: "/AverQel%20Logo/AverQel_Icon.svg",
  },
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  // Browser extensions can add attributes to <html> before React hydrates.
  // The document root is deliberately hydration-tolerant; application UI
  // remains checked normally below it.
  return (
    <html
      lang="en"
      className={cn("scroll-smooth", "font-sans", geist.variable)}
      data-scroll-behavior="smooth"
      suppressHydrationWarning
    >
      <body className="antialiased" suppressHydrationWarning>
        <ThemeProvider>
          <CursorSweepProvider />
          <ToastProvider>
            <AverQelDialogHost />
            <AppTooltipLayer />
            <AuthProvider>
              <div className="flex min-h-[100svh] flex-col">
                <main className="flex-1">{children}</main>
              </div>
            </AuthProvider>
          </ToastProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
