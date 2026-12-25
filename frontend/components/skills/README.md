# Skills UI Components (`components/skills`)

Modular UI for browsing, toggling, inspecting, creating, and installing
AverQel Agent Skills (`SKILL.md`) under `/dashboard/skills`.

## Files

| File | Responsibility |
| --- | --- |
| `index.ts` | Barrel exports. |
| `SkillsWorkspace.tsx` | Search, source filter, stats bar, skill grid, and drawer/modal wiring. |
| `SkillCard.tsx` | Compact skill card with source badge, enable toggle, `View SKILL.md`, and delete action. |
| `SkillDetailDrawer.tsx` | Slide-over drawer displaying metadata and full `SKILL.md` contents. |
| `CreateSkillModal.tsx` | Modal with tabs for creating a custom `SKILL.md` or installing from GitHub. |

## Related backend & API
- Client: [`frontend/lib/api/skills-api.ts`](../../lib/api/skills-api.ts)
- Backend: [`backend/app/skills/README.md`](../../../backend/app/skills/README.md)
