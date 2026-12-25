import { useEffect, useState } from "react";
import RoundedSelect from "@/components/ui/RoundedSelect";

import { updateMCPToolPolicy, type MCPTool, type MCPToolMode } from "@/lib/api/mcp-api";

import MCPToolDescription from "./MCPToolDescription";

const MODES: MCPToolMode[] = ["always_allow", "needs_approval", "blocked"];

export default function MCPToolPermissionTable({
  serverId,
  tools,
  onChanged,
}: {
  serverId: string;
  tools: MCPTool[];
  onChanged?: (tools: MCPTool[]) => void;
}) {
  const [items, setItems] = useState(tools);
  const [saving, setSaving] = useState<string | null>(null);
  useEffect(() => queueMicrotask(() => setItems(tools)), [tools]);

  const changeMode = async (tool: MCPTool, mode: MCPToolMode) => {
    const previous = items;
    const next = items.map((item) => (item.name === tool.name ? { ...item, mode } : item));
    setItems(next);
    setSaving(tool.name);
    try {
      const saved = await updateMCPToolPolicy(serverId, tool.name, mode);
      const finalItems = next.map((item) => (item.name === saved.name ? saved : item));
      setItems(finalItems);
      onChanged?.(finalItems);
    } catch {
      setItems(previous);
    } finally {
      setSaving(null);
    }
  };

  return (
    <section className="mcp-tool-permissions-panel rounded-2xl border border-white/10 bg-white/[0.03] p-5">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold text-white">Tool permissions</h2>
          <p className="mt-1 text-sm text-white/55">
            Individual changes override the master tool permission. Risk and connection safeguards
            can still require approval or block a tool.
          </p>
        </div>
        <span className="text-xs text-white/45">{items.length} tools</span>
      </div>
      {items.length === 0 ? (
        <p className="mt-5 text-sm text-white/50">No tools are available in the current catalog.</p>
      ) : (
        <div className="mcp-tool-permissions-list border-border bg-background/30 mt-4 max-h-[min(38rem,65vh)] overflow-auto overscroll-contain rounded-xl border [scrollbar-width:thin]">
          <table className="w-full min-w-[620px] border-separate border-spacing-0 text-left text-sm">
            <thead className="sticky top-0 z-10 text-xs tracking-wide uppercase">
              <tr>
                <th className="border-border bg-surface-1/95 text-muted-foreground rounded-tl-xl border-b px-4 py-3 font-semibold backdrop-blur-sm">
                  Tool
                </th>
                <th className="border-border bg-surface-1/95 text-muted-foreground border-b px-4 py-3 font-semibold backdrop-blur-sm">
                  Category
                </th>
                <th className="border-border bg-surface-1/95 text-muted-foreground border-b px-4 py-3 font-semibold backdrop-blur-sm">
                  Risk
                </th>
                <th className="border-border bg-surface-1/95 text-muted-foreground rounded-tr-xl border-b px-4 py-3 font-semibold backdrop-blur-sm">
                  Permission
                </th>
              </tr>
            </thead>
            <tbody>
              {items.map((tool, index) => {
                const isLast = index === items.length - 1;
                const cellBorder = isLast ? "" : "border-b border-border/60";
                return (
                  <tr key={tool.name} className="hover:bg-surface-1/40 transition-colors">
                    <td className={`px-4 py-3.5 align-middle ${cellBorder}`}>
                      <MCPToolDescription tool={tool} />
                    </td>
                    <td className={`text-muted-foreground px-4 py-3.5 align-middle ${cellBorder}`}>
                      {tool.category || "General"}
                    </td>
                    <td className={`px-4 py-3.5 align-middle ${cellBorder}`}>
                      <div className="flex flex-wrap gap-1.5">
                        {(tool.risk_labels.length ? tool.risk_labels : ["read"]).map((risk) => (
                          <span
                            key={risk}
                            className="border-border bg-background/50 text-muted-foreground rounded-lg border px-2 py-0.5 text-[11px] font-medium"
                          >
                            {risk.replaceAll("_", " ")}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className={`px-4 py-3.5 align-middle ${cellBorder}`}>
                      <RoundedSelect
                        label={`Permission for ${tool.name}`}
                        value={tool.mode}
                        disabled={saving === tool.name}
                        onChange={(mode) => void changeMode(tool, mode as MCPToolMode)}
                        options={MODES.map((mode) => ({
                          value: mode,
                          label: mode.replaceAll("_", " "),
                        }))}
                        triggerClassName="min-w-0 px-2.5 py-2 text-xs"
                      />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
