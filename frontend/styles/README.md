# `frontend/styles/`

Layered global stylesheets imported in strict cascade order by [`../app/globals.css`](../app/globals.css).

| File / Index | Lines | Scope |
| --- | --- | --- |
| `tokens.css` | 281 | CSS custom properties, theme tokens, and theme crossfade rules |
| `base.css` | 438 | `@layer base`, `@theme inline`, and `@layer utilities` |
| `surfaces.css` | 894 | Component wrappers, badges, sliders, Library previews, and CodeMirror styling |
| `brand-and-motion.css` | 4 | Ordered `@import` index for `brand-and-motion/*.css` |
| `components.css` | 5 | Ordered `@import` index for `components/*.css` |
| `settings-ui.css` | 462 | Settings premium UI surface and control styles |
| `light-theme.css` | 7 | Ordered `@import` index for `light-theme/*.css` |

## Subfolder Layers

- **`brand-and-motion/`**: `scrollbar-and-motion.css` (91), `brand-marks.css` (117), `brand-animations.css` (637), `streaming-and-states.css` (372)
- **`components/`**: `cards-and-dialogs.css` (239), `composer-and-harmonization.css` (307), `tooltips-and-buttons.css` (188), `inputs-and-selects.css` (202), `utility-animations.css` (111)
- **`light-theme/`**: `dashboard.css` (603), `documents.css` (85), `query.css` (320), `deepspace.css` (787), `mcp-and-loading.css` (459), `deletion-and-support.css` (422), `normalization.css` (652)

Keep import order intact so Tailwind v4 cascade precedence does not shift.
