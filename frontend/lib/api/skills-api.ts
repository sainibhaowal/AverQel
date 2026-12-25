import { fetchWithAuth } from "@/lib/api";

export type SkillSource = "builtin" | "custom" | "github";

export type SkillSummary = {
  slug: string;
  name: string;
  description: string;
  category: string;
  tags: string[];
  version: string;
  source: SkillSource;
  source_url: string | null;
  enabled: boolean;
  is_builtin: boolean;
  updated_at: string | null;
};

export type SkillDetail = SkillSummary & {
  body: string;
  content_md: string;
};

export type SkillListResponse = {
  items: SkillSummary[];
  total: number;
  enabled_count: number;
};

export type SkillCreatePayload = {
  content_md?: string;
  name?: string;
  description?: string;
  category?: string;
  tags?: string[];
  version?: string;
  body?: string;
  enabled?: boolean;
};

async function readErrorMessage(response: Response, fallback: string): Promise<string> {
  try {
    const body = (await response.json()) as {
      detail?: string;
      message?: string;
      error?: { message?: string };
    };
    return body.error?.message || body.detail || body.message || fallback;
  } catch {
    return fallback;
  }
}

export const skillsApi = {
  async list(): Promise<SkillListResponse> {
    const res = await fetchWithAuth("/skills");
    if (!res.ok) throw new Error(await readErrorMessage(res, "Could not load skills."));
    return (await res.json()) as SkillListResponse;
  },

  async get(slug: string): Promise<SkillDetail> {
    const res = await fetchWithAuth(`/skills/${encodeURIComponent(slug)}`);
    if (!res.ok) throw new Error(await readErrorMessage(res, "Could not load skill details."));
    return (await res.json()) as SkillDetail;
  },

  async create(payload: SkillCreatePayload): Promise<SkillDetail> {
    const res = await fetchWithAuth("/skills", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await readErrorMessage(res, "Could not create skill."));
    return (await res.json()) as SkillDetail;
  },

  async installFromGitHub(url: string, enabled = true): Promise<SkillDetail> {
    const res = await fetchWithAuth("/skills/install-github", {
      method: "POST",
      body: JSON.stringify({ url, enabled }),
    });
    if (!res.ok) throw new Error(await readErrorMessage(res, "Could not install skill from GitHub."));
    return (await res.json()) as SkillDetail;
  },

  async update(
    slug: string,
    payload: { enabled?: boolean; content_md?: string },
  ): Promise<SkillDetail> {
    const res = await fetchWithAuth(`/skills/${encodeURIComponent(slug)}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await readErrorMessage(res, "Could not update skill."));
    return (await res.json()) as SkillDetail;
  },

  async remove(slug: string): Promise<void> {
    const res = await fetchWithAuth(`/skills/${encodeURIComponent(slug)}`, {
      method: "DELETE",
    });
    if (!res.ok) throw new Error(await readErrorMessage(res, "Could not delete skill."));
  },
};
