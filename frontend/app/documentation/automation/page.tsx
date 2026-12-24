import { DocsCards, DocsSection, DocsShell } from "../_components/DocsShell";

export default function AutomationDocsPage() {
  return (
    <DocsShell
      title="Schedules & Automation"
      intro="Run Query, DeepSpace, or Aevora prompts on a time schedule or in response to external events. Every automation is tenant-owned, auditable, and can be drafted from plain English on the Automations page or via the workspace_automations tool in DeepSpace and Aevora chat."
    >
      <DocsCards
        items={[
          {
            title: "Global time and event triggers",
            body: "Build automations across Query, DeepSpace, and Aevora using time schedules (interval, hourly, daily, weekly) or Composio event triggers (Slack messages, GitHub events, and more).",
          },
          {
            title: "Interactive builder",
            body: "Configure cadence, timezone, run time, target product, prompt, and event filters through a guided UI without drafting or free-form authoring.",
          },
          {
            title: "Auto-linked DeepSpace sessions",
            body: "Each DeepSpace automation automatically creates and links its own dedicated chat session in history so repeated triggers stay organized and never interrupt your active working chat.",
          },
          {
            title: "Dynamic proactive Aevora alerts",
            body: "When Aevora voice mode is on, she generates natural spoken updates for finished automations, ready daily briefings, and urgent or overdue todos. When voice mode is off, updates stay in the Notification Center.",
          },
          {
            title: "Event confirmation",
            body: "Event-based automations start in a pending state and require explicit user confirmation before they can run, after the Composio trigger is registered.",
          },
          {
            title: "Durable run history",
            body: "Every automation run is recorded with its status (queued, running, completed, failed, cancelled) and remains queryable through the run history API.",
          },
          {
            title: "Worker-safe dispatch",
            body: "Celery Beat checks due time automations and claims them with database locking so two workers never execute the same run.",
          },
          {
            title: "Control and audit",
            body: "Pause, resume, edit, delete, and run-now actions are authenticated, tenant-scoped, and auditable.",
          },
        ]}
      />

      <DocsSection title="Trigger types">
        <p>
          <strong>Time triggers</strong> fire on a recurring cadence you define: a fixed interval in
          seconds, every hour, every day at a specific time, or every week on a specific weekday and
          time. Each run executes the configured prompt against the target product.
        </p>
        <p>
          <strong>Event triggers</strong> fire when a registered Composio trigger delivers a matching
          webhook event. You pick a trigger from the Composio catalog, link a connected account, and
          optionally add a filter for matching webhook payload fields. Event automations begin in
          <code>pending_confirmation</code> and must be explicitly confirmed before they become active.
        </p>
      </DocsSection>

      <DocsSection title="Lifecycle">
        <pre className="overflow-x-auto rounded-2xl border border-white/10 bg-black/30 p-5 text-xs leading-6 text-slate-300">
          <code>{`Time automation:  active → Beat dispatch → queued run → worker claim
       → Query/DeepSpace/Aevora execution → result persisted → next-run update

Event automation:  created (pending_confirmation) → user confirms
       → Composio trigger registered → active → webhook event received
       → filter matched → queued run → execution → result persisted`}</code>
        </pre>
      </DocsSection>

      <DocsSection title="How to use it">
        <ol className="list-decimal space-y-2 pl-6">
          <li>
            Open <strong>Automations</strong> from the global navigation and either describe the
            workflow in plain English (using <strong>Draft with AI</strong>) or create it manually.
            DeepSpace automations automatically create their own dedicated chat session if you
            leave the conversation selector on <strong>Auto-create</strong>. You can also ask
            DeepSpace or Aevora in chat to draft or create an automation via{" "}
            <code>workspace_automations</code>.
          </li>
          <li>
            Choose a <strong>Time schedule</strong> or <strong>Composio event</strong> trigger, then set
            the cadence, timezone, and run time (or pick a trigger and connected account for events).
          </li>
          <li>
            Select the target product: <strong>Query</strong>, <strong>DeepSpace</strong>, or
            <strong>Aevora</strong>. Then enter the prompt to run. DeepSpace automations need a
            conversation and Aevora automations need a session selected; Query can start a new
            conversation on every run or continue one you pick.
          </li>
          <li>
            For event automations, confirm the automation to register the Composio trigger and activate
            it.
          </li>
          <li>
            Use pause/resume to control scheduling, run-now to execute immediately, and run history to
            inspect outcomes.
          </li>
        </ol>
      </DocsSection>

      <DocsSection title="Notifications and Aevora announcements">
        <p>
          Every finished automation run is announced in your open AverQel tabs. Runs in Query or
          Aevora also add an entry to your <strong>notification centre</strong>; a run in its own
          DeepSpace session records the outcome in that session&apos;s history instead of duplicating
          the notification. When <strong>Aevora&apos;s voice mode is on</strong>, including while
          you are talking with her, she queues a short spoken update about the finished run
          and says it in her natural voice as soon as her current sentence ends. When Aevora is off,
          nothing is spoken; the popup and notification centre entry remain, and results are always
          available in the target product&apos;s history.
        </p>
      </DocsSection>

      <DocsSection title="Existing schedules unchanged">
        <p>
          DeepSpace schedules (<code>/deepspace/schedules</code>) and Documents automation schedules
          continue to work exactly as before. The new global Automations feature is additive and does
          not alter existing schedule behavior.
        </p>
      </DocsSection>

      <DocsSection title="Operational requirements">
        <p>
          Automatic time dispatch requires the worker and Celery Beat services to be running against
          the same database and broker. Event delivery requires <code>AVERQEL_PUBLIC_ORIGIN</code> to be
          set so Composio can deliver webhooks to
          <code>/api/v1/automations/webhooks/composio</code>. Every deployment should set its own rate,
          retention, notification, and concurrency limits before exposing automations to a large tenant
          population.
        </p>
      </DocsSection>
    </DocsShell>
  );
}
