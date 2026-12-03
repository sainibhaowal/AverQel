import { DocsCards, DocsSection, DocsShell } from "../_components/DocsShell";

export default function PrivacySecurityPage() {
  return (
    <DocsShell
      title="Privacy & security"
      intro="AverQel applies authentication, tenant and user authorization, and integration policies in its backend. These controls reduce unauthorized access; they do not mean that all content is client-only or invisible to the service."
    >
      <DocsCards
        items={[
          {
            title: "Tenant and user isolation",
            body: "Protected API routes scope reads and writes to the authenticated account, tenant, resource ownership, and role permissions.",
          },
          {
            title: "Credential handling",
            body: "Provider and OAuth credential material is handled by backend services and is not intended to be returned in normal frontend responses. Exact protection depends on configured encryption keys and deployment practices.",
          },
          {
            title: "Tool authorization",
            body: "Connected tools are governed by ownership, enabled status, provider policy, tool modes, risk limits, and required approvals.",
          },
          {
            title: "Content boundaries",
            body: "New support and feedback content is stored by AverQel and readable by authorized platform administrators. Legacy encrypted records are not readable in the current interface.",
          },
        ]}
      />
      <DocsSection title="MCP account and tenant isolation">
        <p>
          MCP connection lookups are scoped by tenant, user, and provider connection. DeepSpace tool
          execution checks the owning account and relevant connection and conversation permissions;
          frontend state is not authorization evidence. Review a provider&apos;s requested scopes
          and policy before connecting it.
        </p>
      </DocsSection>
      <DocsSection title="OAuth consent and secret lifecycle">
        <ul className="list-disc space-y-2 pl-6">
          <li>
            For an app that requires OAuth, users consent through the app&apos;s authorization flow;
            AverQel does not need the provider password. Composio apps may use other supported
            authentication methods.
          </li>
          <li>
            Each AverQel user supplies their own Composio project API key. AverQel encrypts the key
            at rest, but the running backend decrypts it to make Composio requests; it is not
            end-to-end encrypted from the server. Model-provider credentials use their separate
            encrypted storage path.
          </li>
          <li>
            Only safe account details and tool information needed by the interface should be exposed
            to the owning user. Connected app sessions remain scoped to that AverQel user.
          </li>
          <li>
            Removing a Composio key or disconnecting an app removes its local AverQel session state;
            revoke remote authorization in Composio or the connected provider as well when needed.
            Remote revocation and data deletion behavior depend on those services.
          </li>
        </ul>
      </DocsSection>
      <DocsSection title="Sign-in MFA and support data">
        <p>
          TOTP MFA remains required for platform-admin actions. All signed-in users must also enroll
          an authenticator and verify their current session before using Support or Feedback. These
          features do not ask users for a separate encryption passphrase. New message content and
          attachments are stored by AverQel and are readable by authorized platform administrators.
          This change does not alter encryption or access controls for credentials, other product
          data, or external integrations.
        </p>
        <p>
          Existing support and feedback records created with the previous browser-encryption flow
          remain encrypted and are not readable in the current interface. Composio key encryption
          protects credentials at rest; AverQel&apos;s running server must decrypt them to call
          Composio.
        </p>
      </DocsSection>
      <DocsSection title="Permission modes and precedence">
        <p>
          MCP controls can include Read-only, Always allow, Needs approval, or Blocked modes, along
          with connection, conversation, and risk limits. A more restrictive applicable rule should
          prevent a tool call. Always allow does not bypass backend authorization, provider state,
          or platform safety rules. Review the connector guide for current precedence details.
        </p>
      </DocsSection>
      <DocsSection title="AI providers and content processing">
        <p>
          When a user sends a prompt or document question to an external model provider, the backend
          sends the content needed for that request to the configured provider. Provider retention,
          processing location, and contractual terms are separate from AverQel&apos;s tenant access
          controls. Use a provider approved for the data you intend to process.
        </p>
      </DocsSection>
      <DocsSection title="Qel Connect and encryption">
        <p>
          Qel Connect chat includes client encryption helpers and an optional server-mediated sealed
          storage mode. The Qel Connect connection code is available through the API, and the sealed
          mode can be opened by the API for authorized members. Do not treat Qel Connect chat as
          zero-knowledge or server-blind end-to-end encryption. Qel Connect documents are processed
          server-side. See the{" "}
          <a className="text-primary underline" href="/documentation/collections-sharing">
            Qel Connect guide
          </a>{" "}
          for details.
        </p>
      </DocsSection>
      <DocsSection title="Admin and operational boundaries">
        <p>
          Administrative access is role- and route-specific, and platform-wide routes require an
          account in the configured platform-admin allowlist. Authorized platform administrators
          can read support and feedback message content; the feedback queue omits submitter email and
          account IDs. Internal notes are not returned to submitters. Legacy Support Manager and
          Feedback Manager assignments do not grant access to those queues. Designated Qel Connect
          moderators can read report details only inside their active tenant. Privileged support,
          feedback, and moderation reads and changes are recorded in the audit log.
        </p>
        <p>
          Support and Feedback content is subject to the service&apos;s access controls and storage
          protections. Do not include passwords, API keys, recovery codes, private documents, or
          other secrets in a support request.
        </p>
        <p>
          The default account view shows email, status, roles, and MFA status without per-user usage
          counts or recent activity. Global worker metrics require platform-admin access, and the
          public gateway blocks the raw Prometheus route.
        </p>
        <p>
          Operators must protect signing and encryption keys, database and object-storage access,
          OAuth credentials, backups, logs, network egress, and administrative accounts. Production
          security depends on deployment configuration, patching, monitoring, incident response, and
          verified restore procedures as well as application code.
        </p>
      </DocsSection>
    </DocsShell>
  );
}
