import { redirect } from "next/navigation";

/**
 * The public landing page lives in the standalone `web/` frontend.
 * The main app root sends visitors into the workspace; the dashboard
 * AuthGuard redirects logged-out users to /auth/login.
 */
export default function Home() {
  redirect("/dashboard");
}
