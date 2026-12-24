# Dashboard design decisions

Short rationale for choices made during the premium UI pass. Newest phases are appended below their phase heading.

## Baseline / process

- Work stays frontend-only under `dashboard/` plus docs. Backend, deploy, config and root scripts are untouched.
- Working tree already contained unrelated uncommitted backend/dashboard work when this branch was created. Those files are left as-is; only design-pass files are staged per phase.
- Local Node default (18) cannot run Vite 8. All commands use nvm Node 26 (`$HOME/.nvm/versions/node/v26.13.1/bin`). Documented in the dashboard README.
- Playwright and axe are run from a scratch directory via npx, never added to `package.json`. Screenshots live in `dashboard/.screenshots/` (gitignored).
- Baseline screenshots live in `dashboard/.screenshots/baseline/`.

## Phase 1 — Foundation

- Fonts: self-hosted variable packages `@fontsource-variable/inter@5.3.1` (UI sans), `@fontsource-variable/newsreader@5.3.1` (display serif), `@fontsource-variable/jetbrains-mono@5.3.1` (mono). All OFL-1.1, all published more than two weeks before this pass. Only Latin woff2 subsets are imported; `font-display: swap`; critical UI sans is preloaded.
- Syntax highlighter: `highlight.js@11.12.0` (BSD-3-Clause, published Aug 2026) imported lazily per code block; only a small registered language set is included.
- Existing Markdown deps pinned to exact versions: `react-markdown@10.1.0`, `rehype-sanitize@6.0.0`, `remark-gfm@4.0.1`. No raw HTML is enabled.
- Theme: dark is the default; `light`, `dark` and `auto` (follows `prefers-color-scheme`) are supported. Persisted under the single existing `athena.theme` localStorage key (`light`, `dark` or `auto`). No other localStorage keys.
- Palettes avoid pure black: dark base `#0b1210` (near-black green-tinted charcoal), light base `#f6f5f0` (warm paper). One teal accent family retained (`#7fd1bb` dark / `#0f7f6c` light for AA contrast on paper).
- Four surface levels per theme plus sidebar base; borders are 1px low-opacity; cards get a 1px subtle top highlight via inset box-shadow.
- CSS split into `dashboard/src/styles/`: `tokens.css`, `base.css`, `components.css`, `shell.css`, `pages.css`, `chat.css`, `utilities.css`, `styleguide.css`, with cascade layers declared in `main.tsx` (`@layer tokens, base, components, pages, utilities;`) so layer order is explicit and imports stay order-independent.
- Icons standardised on a 24x24 grid, 1.6 stroke width, round caps/joins, 18px default; brand mark keeps its own 48 grid.
