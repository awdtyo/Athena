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

## Phase 2 — Shell & navigation

- One command surface replaces extra navigation chrome: `Ctrl/Cmd+K` (and the sidebar "Jump to…" affordance / topbar search button) opens a palette that searches pages, actions, theme choices and already-loaded conversations. No new API calls are made from the palette.
- Keyboard model matches ARIA combobox/listbox: focus stays on the input, ArrowUp/Down wrap, Home/End jump, Enter runs, Escape closes, Tab cycles between input and close button. Focus returns to the trigger on close.
- The palette is only mounted while open and resets its query on open, so state is always fresh and closed palette tests stay simple. `activeIndex` is clamped at render instead of via an effect.
- Mobile navigation uses a fixed bottom tab bar with the four highest-frequency destinations (Chat, Tasks, Research) plus a "More" bottom sheet for the remaining five pages. The existing drawer/sidebar stays for conversation history. Both use `env(safe-area-inset-bottom)` and 44px minimum touch targets.
- At <=600px the topbar collapses to one row and hides the routing/provider text badges; the compact status pill, search and theme buttons remain. Full routing metadata stays visible from 601px up and on the Intelligence page.
- `createRuntimeApi()` is async and imports `mockApi` only in demo mode, so the demo dataset is no longer in the production entry chunk.

## Phase 3 — Chat

- Markdown links: the rehype-sanitize schema restricts `href` protocols to `http`, `https`, `mailto`, and the `a` component only renders an anchor for those prefixes; everything else becomes muted plain text. All rendered anchors open in a new tab with `rel="noopener noreferrer"`.
- Images are never rendered as `<img>`. A remote `https?://` image becomes a plain external link with the alt text; anything else becomes plain text. This removes remote image loading entirely without changing Markdown syntax support.
- Code blocks: `pre` is replaced by `CodeBlock`, which extracts language and raw code from the child `code` element. Highlighting is lazy (`lib/highlight.ts` dynamically imports `highlight.js/lib/core` plus 13 language modules on first code block) and stays out of the entry chunk. Because `dangerouslySetInnerHTML` is forbidden, highlight.js's flat `<span class="hljs-...">` output is parsed into `{text, className}` tokens and rendered as React spans. Unknown languages render plain code.
- Copy uses `navigator.clipboard.writeText` with a transient copied/failed state and a polite live region; no fallback DOM hacks.
- Streaming: when an assistant message has no tokens yet it shows a pulsing BrandMark with "Thinking…"; the existing streaming cursor remains for partial text.
- Scrolling: stick-to-bottom is preserved while near the bottom; scrolling up shows a small "Jump to latest" pill which scrolls smoothly unless `prefers-reduced-motion` is set.
- No message edit/regenerate actions were added because the backend API has no endpoints for them.

## Phase 4 — Evidence & action cards

- `CitationPill` is a link, not a button: clicking opens the source in a new tab. The hover/focus popover uses `::after { content: attr(data-citation-tooltip) }` instead of extra DOM text, so answer text selection, copy and screen-reader output stay clean and the accessible name is simply "Source S1: title".
- `CitationText` only replaces markers present in the returned citations; unknown `[S#]` markers remain visible as plain text so unsupported citations are still noticeable.
- Source letter badges use the first alphanumeric character of the domain (`example.org` → `E`) so scanning a source list is fast without favicon requests.
- Tool activity chips moved into `ActivityChip`/`ActivityChipList` and helpers into `lib/activity.ts` (clean Fast Refresh boundaries). Chips keep the existing label/status/summary/error markup classes and add a small status dot.
- Approval cards: friendly titles are mapped from known Google tool names (unknown tools fall back to the raw name, shown in the kicker along with the tool id). Destructive delete actions get a clear warning banner; non-pending states explain what happened instead of looking broken. Auto-expire timers and all existing previews/labels are unchanged.
- Styleguide is a lazy-loaded page rendered inside the main region when `?styleguide` is present or opened from the palette, and only enabled when `import.meta.env.DEV` or demo mode. Closing it removes the query parameter.


## Phase 5 — Today home

- `'today'` is now a first-class `DashboardView` and the default landing view. It is lazy-loaded like the other pages. Navigation order: Today, Chat, Tasks, Research, Files, Google, Memory, Intelligence, System; mobile tab bar keeps five slots (Today, Chat, Tasks, Research, More) with the More sheet holding the rest.
- Today reuses existing endpoints only: daily briefing, tasks, reminders, Google status, system status and search usage. Tasks on Today always request the unfiltered list (`loadTasks` accepts an optional filter override), so filter state from the Tasks page does not distort the overview. No new polling loop is added on Today; per-card Refresh buttons reuse the existing loaders.
- The Google card intentionally stops at connection, account and ready-service count because the backend exposes no calendar-events or next-events endpoint. No invented endpoint was added.
- Copy lives in `src/lib/copy.ts` (`greetingForDate`, `todayDateLabel`, `TODAY_COPY`): the greeting is "Good morning/afternoon/evening, sir." from local time. Due labels and gauge/byte formatting live in `src/lib/today.ts` so components stay Fast Refresh friendly.
- The briefing footnote prints the timezone once when the briefing timezone matches the workspace timezone, and both values when they differ.
- Found and fixed a pre-existing unclosed `@media (prefers-reduced-motion: reduce)` rule near the end of `pages.css` that had nested all later page styles inside the reduced-motion query. This made Today (and Google/System/etc. at normal motion settings) render unstyled; the brace is now closed and the file's brace depth balances to zero.


## Phase 6 — Voice visual

- The orb is purely a visual layer inside `VoiceStatus` and is `aria-hidden="true"`; existing status text, live regions (`status`/`alert`), the `Microphone input level` meter (`role="meter"`, clamped `aria-valuenow`), cancel/dismiss buttons and mic button labels are unchanged so voice behaviour and the existing interaction tests stay intact.
- The level comes from the existing `level` prop, clamped and validated to 0–1, passed as the `--voice-level` custom property. CSS uses it to scale the halo and core; state classes switch the core glyph (mic, bars, dots) and colour treatment.
- Transcript captions use the existing "Heard" label in a small uppercase sans caption above the transcript set in the display serif with an accent left rule; timings stay mono and only show while idle.
- Under `prefers-reduced-motion: reduce` the orb ring, halo and glyph animations are disabled, while the linear meter still conveys level.


## Phase 7 — Motion & performance

- Page navigation calls `withViewTransition` from `src/lib/motion.ts`: when `document.startViewTransition` exists and reduced motion is not requested, the view state update runs inside `flushSync` so the browser can snapshot before/after; otherwise the state update runs directly. View transitions only animate root opacity (150ms); individual page content keeps its existing 4px fade-up entry (220ms).
- Motion is limited to short fades, 4px slides and press-scale feedback on interactive elements; all animation is disabled or shortened under `prefers-reduced-motion: reduce` (including `::view-transition-*` pseudo-elements and the voice orb).
- Content-level loading (boot screen, lazy page Suspense fallback, cards/messages/research/system/etc.) uses shimmer skeletons. Small spinners remain only inside action buttons (login, composer send, voice busy) where they indicate an in-progress action rather than page content.
- Bundle splitting is done in `vite.config.ts` with `manualChunks`: React runtime packages go to `react-vendor` and the Markdown/sanitize/GitHub-flavoured-markdown dependency graph goes to `markdown-vendor`. This keeps every chunk below the 500 kB warning threshold and gives long-lived vendor caching without lazy-rendering Markdown or changing chat behaviour. Demo `mockApi` and lazy pages/highlight languages remain separate chunks. Total JS is roughly unchanged; the entry is about 386 kB smaller and the two vendor chunks are shared.


## Phase 8 — Brand & install readiness

- All brand assets are local files in `dashboard/public/`: a square `favicon.svg` matching the in-app BrandMark (circle, four-point star, centre dot) and maskable 192/512 PNGs rendered from the same geometry with extra padding for the maskable safe zone. No icon CDN, font service or remote manifest is referenced.
- `manifest.webmanifest` requests `standalone` display, `start_url`/`scope` `/`, dark background/theme colours and lists the SVG plus both PNGs (any + maskable). The HTML `apple-touch-icon` points at the 192 PNG, which covers iOS home-screen installs.
- `index.html` ships two `theme-color` metas gated by `prefers-color-scheme` so first paint matches the system even before JavaScript runs. An inline head script resolves stored `athena.theme` (or the system preference) and collapses the metas into one with the resolved colour; `useTheme` performs the same collapse and update on runtime switches, so there is always exactly one authoritative `theme-color`. The boot theme script still only reads `athena.theme`.
- Login polish stays CSS-only: layered radial accent glows and a diagonal background gradient on `.login-screen`, a subtle vignette via `::before`, and a top-left surface highlight plus `backdrop-filter: blur(10px)` on `.login-card`. No node structures or focus behaviour changed.
- `LOGIN_COPY`, `LANDING_COPY` and `BOOT_COPY` were added to `src/lib/copy.ts` as the single source of truth for those screens' microcopy. Existing text was moved verbatim (same accessible names and headings), so tests and screen-reader labels are unchanged.


## Phase 9 — Accessibility & final QA

- `*-soft` colour tokens are background surfaces, not text colours. In dark mode `--color-accent-soft`, `--color-success-soft`, `--color-warning-soft`, `--color-danger-soft` and `--color-demo-soft` are now dark tinted surfaces (`#173b33`, `#143526`, `#3a2c14`, `#3d1d1a`, `#352338`) that pair with the pastel `--color-accent/success/warning/danger/demo` foregrounds at ≥6:1. Light-theme soft tokens keep their pale pastel values with the darker light foregrounds. Soft tokens should only be used behind foregrounds that pass against them; text on accent-soft uses `--color-accent-ink`.
- Ring/glow highlights that previously used a soft background token in `box-shadow` or gradients now use `color-mix(in srgb, var(--color-*) 28%, transparent)` (or 16% for the Today briefing glow), so they stay visible in both themes without being tied to the background-surface palette.
- Light `--color-text-subtle` became `#5c6d65` and light `--color-success` `#1a7042`; dark `--color-text-subtle` became `#8a9c92`. The light changes also fix the mobile tab labels and provider captions that were just under 4.5:1, and the dark change fixes the selected command-palette hint.
- axe-core is a QA-only tool run from `/tmp/pw` against the dev and preview servers; it is not a project dependency and adds nothing to the bundle. Phase 9's audit covered all pages in demo mode (both themes, desktop and mobile viewports), the palette, More sheet and styleguide, plus the login screen with stubbed API responses.


## Phase 10 — Documentation & final gate

- `dashboard/README.md` is the single operational reference: it now documents the design tokens/layers/theme contract, self-hosted fonts, local brand assets, the hidden `?styleguide` page, accessibility expectations, bundle splitting, and the Pi deployment sequence. Pi deploy commands use placeholders for the static web root/service because the repository ships no dashboard service unit; using `npm run preview` behind Tailscale Serve remains the fallback.
- The README's behaviour notes were corrected where the design pass changed them: messages use the safe Markdown renderer, the theme defaults to dark with light/auto modes, Today is the default view, the mobile tab bar has five slots, and message editing/regeneration remains unavailable because no backend endpoints exist.
- Final gate results (branch `design/premium-ui`): typecheck and lint clean; 187 tests in 30 files pass (baseline 150 in 23); build completes with zero warnings and no chunk over 500 kB; axe-core reports zero violations across 38 page/overlay/login scans; `dist/` references only local assets (four woff2 fonts bundled, local favicon/manifest/icons), with no CDN or analytics patterns. The only URLs left in built JS are SVG/MathML namespace constants, dependency documentation links, demo example/invalid links, Google OAuth scope identifiers and the loopback default API URL.
- The backend suite was run with `.venv/bin/python -m pytest backend/tests -q` (plain `python` is not on PATH): 313 passed, 1 failed. The failure is pre-existing and date-driven: `backend/tests/test_google_chat.py::test_google_calendar_timezone_and_naive_past_rejected` hardcodes the valid event at 2026-12-23 09:00 +05:30, which is now in the past, so the tool correctly rejects it as not future. Per the frontend-only constraint no backend or backend test file was edited. Because the final gate requires the backend suite to pass, `design/premium-ui` was not merged into `main`; a separate backend fix (relative future date in the test) is needed, then rerun the backend suite and merge.
