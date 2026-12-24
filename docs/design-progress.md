# Dashboard premium UI — progress log

Branch: `design/premium-ui`
Goal: calm, composed butler-assistant dashboard (dark by default, matching light theme, single teal accent, serif display headings, quiet motion, short copy).

## Baseline (before any change)

- Node used: `v26.13.1` (system default Node 18 cannot run Vite 8; activate nvm 26 before any command).
- `npm test -- --run`: **150 passed / 23 files** (all green).
- `npm run typecheck`: clean.
- `npm run lint`: clean.
- `npm run build`: succeeded with **one chunk-size warning** (`index-*.js` 660.14 kB / gzip 188.70 kB > 500 kB).
  - `dist/index.html` 0.88 kB (gzip 0.49)
  - `dist/assets/index-*.css` 84.76 kB (gzip 12.80)
  - `dist/assets/SystemPage-*.js` 16.32 kB (gzip 4.11)
  - `dist/assets/MemoryPage-*.js` 16.34 kB (gzip 4.63)
  - `dist/assets/TasksPage-*.js` 19.86 kB (gzip 4.67)
  - `dist/assets/GooglePage-*.js` 22.22 kB (gzip 5.84)
  - `dist/assets/IntelligencePage-*.js` 25.86 kB (gzip 6.43)
  - `dist/assets/FilesPage-*.js` 26.34 kB (gzip 6.33)
  - `dist/assets/ResearchPage-*.js` 29.96 kB (gzip 6.52)
  - `dist/assets/index-*.js` 660.14 kB (gzip 188.70)
- Screenshots: `dashboard/.screenshots/baseline/` — every page at 390x844 and 1440x900, dark and light themes, demo mode (`VITE_ATHENA_DEMO_MODE=true`), reviewed.
  - Observed baseline issues: the "light" theme currently renders dark (tokens `:root` uses dark colors), no self-hosted fonts, sidebar/topbar dense, no Today home, no command palette, no mobile bottom tabs, raw JSON approval arguments, no code-block copy/highlighting, no citation pills, no voice orb, mock API bundled into production entry.
- Demo mode: run dev with `VITE_ATHENA_DEMO_MODE=true npm run dev` (or set it in gitignored `.env.local`). Uses `MockAthenaApi` in memory, no backend.
- Screenshot tooling: Playwright 1.57.0 via `/tmp/pw` (not added to package.json); Chromium from existing cache.

## Phases

| Phase | Status | Notes | Remaining issues |
| --- | --- | --- | --- |
| 1 — Foundation | done | Rebuilt tokens (dark default, light, auto; 4 surfaces, spacing/type/motion scales, AA palette); self-hosted Inter/Newsreader/JetBrains Mono Latin variable woff2 with preload; split app.css into base/components/shell/landing/chat/pages/responsive/utilities under @layer; standardized Icons to 24 grid/1.6 stroke. Tests 150, typecheck/lint/build pass; screenshots reviewed in both themes and viewports. | Build chunk warning still present (addressed phase 7). Light theme now actually light. |
| 2 — Shell & navigation | done | Command palette (Ctrl/Cmd+K; fuzzy-ish substring search over pages, actions, themes, loaded conversations; ArrowUp/Down/Home/End/Enter/Escape/Tab trap; combobox/listbox ARIA), Sidebar "Jump to…" trigger + shortcut hint, Topbar search button; mobile tab bar (Chat/Tasks/Research/More) with focus-trapped More sheet (Files, Google, Memory, Intelligence, System), safe-area padding, dvh shell, 44px touch targets; compact mobile topbar hides provider/routing badges under 600px. Added `src/shell.test.tsx` (5 tests: palette keyboard/theme/search/trap, theme switching, mobile nav, lazy mock loading). 155 tests pass, typecheck/lint/build clean. Screenshots reviewed in `.screenshots/phase2/`. | Chunk warning remains (index 584 kB; phase 7). |
| 3 — Chat | done | Markdown: only http/https/mailto links (all `target="_blank" rel="noopener noreferrer"`), every other protocol/relative link downgraded to plain text; images rendered as safe plain links (never `<img>`); fenced code gets a language header, copy button (with status feedback) and lazy highlight.js token rendering via a small registered language set (no HTML injection); unknown languages stay plain copyable code. Streaming thinking placeholder uses a pulsing BrandMark; "Jump to latest" pill appears when scrolled away from the bottom and scrolls back (respects reduced motion). Added 7 tests (Markdown safety/links/images/copy/highlight/unknown language, thinking state, jump-to-latest). 162 tests pass. Screenshots in `.screenshots/phase3/`. | Chunk warning remains (index 590 kB; phase 7). |
| 4 — Evidence & action cards | done | Added `CitationPill` (compact marker pill linking to safe http/https sources, CSS tooltip from data attributes, accessible "Source S1: title" name), `CitationText` (replaces `[S#]` markers in research answers with inline pills, unknown markers stay text), `SourceList` (letter badge per domain + safe links) wired into chat message sources and research synthesis; research citation lists upgraded to pills. `ActivityChip`/`ActivityChipList` extracted with status dot and tone classes (running/pending pulse, completed/executed green, failed danger). Approval cards now show friendly action titles, destructive-action warning banner, lifecycle guidance for approved/executed/rejected/expired/failed, warning-coloured delete previews and state border colours; existing previews/timers preserved. Hidden Styleguide page at `?styleguide` (dev or demo mode), reachable from command palette: colour tokens, typography, buttons/inputs, citations/sources, activity chips, approval cards, Markdown/code. Tests 170 pass; 3 research tests updated for inline citation pills. Screenshots in `.screenshots/phase4/`. | Chunk warning remains (index 594 kB; phase 7). |
| 5 — Today home | done | New default landing page (`TodayPage`, lazy-loaded) with butler greeting ("Good morning/afternoon/evening, sir.") and date, quick actions (New conversation, View tasks) and six cards: Daily briefing (summary, counts, timezone), Tasks due, Reminders, Google connected services, System vitals (gauges for CPU/memory/disk/temperature), Search research allowance. Each card has a loading skeleton, error + retry and quiet empty state. `lib/copy.ts` holds greeting/date/copy; `lib/today.ts` holds due/gauge/format helpers. Today added first in Sidebar, palette and mobile tab bar (now Today, Chat, Tasks, Research, More). Today loads existing endpoints once without polling; task filters bypassed via optional filter override. Fixed pre-existing unclosed `@media (prefers-reduced-motion: reduce)` block in `pages.css` that was swallowing later styles (including Today and Google/system pages). Added `src/today.test.tsx` (5 tests); existing tests updated to open Chat explicitly and account for Today preloading. 175 tests pass, typecheck/lint/build clean; screenshots reviewed in `.screenshots/phase5/`. | Chunk warning remains (index 595.77 kB; phase 7). No calendar-events/next-event API exists, so the Google card shows connection/account/ready-service status only. |
| 6 — Voice visual | done | Voice status panel now renders a state-driven orb (mic while listening, equalizer bars while speaking, bouncing dots while waiting/transcribing/speaking up, muted when interrupted) whose halo/core respond to the existing microphone `level` via a clamped `--voice-level` CSS variable; kept the accessible linear `role="meter"` input meter and speaking bars for screen readers and reduced-motion environments. Transcript is restyled as a caption block with accent rule and serif display text; error/idle/timings layouts preserved. Added `src/components/VoiceControls.test.tsx` (9 tests covering idle/timings, listening meter clamping, speaking caption, waiting states, error dismiss and mic labels/unavailable). 184 tests pass, typecheck/lint/build clean. Screenshots in `.screenshots/phase6/` (listening and post-send speaking, desktop/mobile, dark/light). | Chunk warning remains (index 596.39 kB; phase 7). |
| 7 — Motion & performance | pending | | |
| 8 — Brand & install readiness | pending | | |
| 9 — Accessibility & final QA | pending | | |
| 10 — Docs | pending | | |
