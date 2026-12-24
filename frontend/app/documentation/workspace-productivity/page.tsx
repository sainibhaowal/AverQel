import { DocsCards, DocsSection, DocsShell } from "../_components/DocsShell";

export default function WorkspaceProductivityDocsPage() {
  return (
    <DocsShell
      title="Workspace Productivity, Briefing & Desktop"
      intro="AverQel brings persistent tasks, proactive daily briefings, explicit user memory, unified mail and calendar triage, custom personas and playbooks, pinned bookmarks, desktop quick spotlight, and hands-free Aevora wake-word activation into one workspace. Control these features in the UI or use DeepSpace and Aevora."
    >
      <DocsCards
        items={[
          {
            title: "Persistent Todo & Project Workspace",
            id: "todos",
            body: "Track tasks across sessions at /dashboard/todos with priorities, due dates, project tags, subtasks, and completion history. Ask DeepSpace or Aevora to create, update, or complete tasks at any time.",
          },
          {
            title: "Proactive Daily Briefing",
            id: "daily-briefing",
            body: "The dashboard Today panel loads a database-only briefing summary, so your home view stays fast and does not call live mail or calendar tools. Open /dashboard/briefing to view a generated OpenUI page with summary KPIs, inbox highlights, tasks, calendar, visual analytics, alerts and schedules, pins, today's focus plan, automation activity, memory context, ready drafts, live weather, news headlines, and discover stories. The page is saved in the database, so it loads across devices. Use Refresh to regenerate it. Ask DeepSpace or Aevora for a text or JSON briefing summary instead of the rendered page. OpenUI Lang powers the Daily Briefing page. It does not render every DeepSpace, Query, or Aevora chat response. When mail or calendar MCP is connected, AverQel creates a pausable morning triage schedule. Each cycle builds the live briefing, saves the page, prepares reply drafts, posts a workspace notification, and can announce it through Aevora. The worker never sends drafts. Manage the schedule at /dashboard/briefing. Loading a live briefing while mail or calendar is connected reactivates a paused schedule.",
          },
          {
            title: "Unified Dashboard Workspace",
            body: "The dashboard at /dashboard brings together Document Organization, Qel Connect spaces, Todos, Daily Briefing, Memory, Inbox & Calendar, Personas & Playbooks, Pins, Quick Spotlight, and Aevora alongside notifications, storage and plan usage, DeepSpace operational health, and MCP saved-versus-connected status. Each widget loads and retries independently. Opening the dashboard never requests microphone access. Voice starts only after you open Aevora and explicitly start voice or enable Wake Word.",
          },
          {
            title: "Explicit User Memory Manager",
            body: "Inspect, search, add, edit, or delete facts remembered across sessions at /dashboard/memory, and toggle automatic capture or retrieval preferences with full transparency.",
          },
          {
            title: "Unified Mail & Calendar",
            id: "inbox-calendar",
            body: "Connect Gmail, Outlook, or Google Calendar in MCP Servers to triage your inbox, draft replies, view upcoming events, and turn any email into a persistent todo in one click at /dashboard/inbox.",
          },
          {
            title: "Custom Personas & Playbooks",
            id: "personas-playbooks",
            body: "Switch assistant tone and instructions (such as Executive Assistant, Deep Researcher, or Senior Code Reviewer) or save and run multi-step playbooks at /dashboard/personas (or via workspace_personas run_playbook). Active personas automatically shape DeepSpace and Aevora.",
          },
          {
            title: "Pinned Messages & Bookmarks",
            id: "pinned-items",
            body: "Save important findings, snippets, and answers across DeepSpace, Grounded Query, and Aevora in /dashboard/pins for instant recall.",
          },
          {
            title: "Quick Spotlight Launcher",
            id: "quick-spotlight",
            body: "In AverQel Desktop, press Ctrl+Shift+Space (Linux/Windows) or Cmd+Shift+Space (macOS), or visit /dashboard/quick-ask, to open a compact always-on-top spotlight window for DeepSpace prompts, Grounded Query searches, or quick todo capture.",
          },
          {
            title: "Dual Browser + Server Aevora Wake Word",
            body: "Wake Word is off by default. Enable it in Aevora (/dashboard/aevora), where the browser asks for microphone permission. Then say \"Hey Aevora\", \"Hi Aevora\", \"Aevora\", or your custom assistant name to activate live voice hands-free. Trailing commands are extracted automatically, with backend wake-word gating as a fallback. Reloading the dashboard does not auto-start microphone listening.",
          },
        ]}
      />

      <DocsSection title="Native DeepSpace & Aevora Integration">
        <p>
          Every workspace surface is natively wired into both DeepSpace chat and Aevora real-time
          voice. When you ask DeepSpace or Aevora to manage your tasks, summarize your day, recall
          or forget a memory, triage your inbox, switch personas, or pin an insight, they invoke
          authenticated, tenant-scoped workspace tools directly on your behalf.
        </p>
        <ul>
          <li>
            <strong>Persistent Todos vs. Execution Steps:</strong> Your cross-session tasks live in
            the Workspace Todos ledger, completely separate from DeepSpace&apos;s internal step-by-step
            planning ledger.
          </li>
          <li>
            <strong>Tenant &amp; User Isolation:</strong> All workspace data, memories, personas,
            and pins are strictly scoped to your authenticated account and tenant.
          </li>
          <li>
            <strong>Optional External Connections:</strong> Mail and calendar triage gracefully
            connects through your enabled MCP accounts when configured, while all local workspace
            features work immediately out of the box.
          </li>
        </ul>
      </DocsSection>
    </DocsShell>
  );
}
