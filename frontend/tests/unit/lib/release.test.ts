import { describe, expect, it } from "vitest";
import { appVersionLabel } from "@/lib/release";

describe("appVersionLabel", () => {
  it("shows the release base and main channel for an immutable VPS build", () => {
    expect(appVersionLabel("v1.8.0-main.499c769da616")).toBe("v1.8.0 main");
  });

  it("keeps published release versions unchanged", () => {
    expect(appVersionLabel("v1.8.0")).toBe("v1.8.0");
  });

  it("keeps the no-release fallback explicit", () => {
    expect(appVersionLabel("v0.0.0-main.499c769da616")).toBe("v0.0.0 main");
  });

  it("keeps development labels unchanged", () => {
    expect(appVersionLabel("development")).toBe("development");
  });
});
