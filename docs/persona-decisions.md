# Persona decisions

## Goal and constraints

ATHENA now speaks with a calm, Jarvis-style butler personality: composed,
precise, dryly witty, candid and discreet; addresses the user as "sir"
naturally (not in every sentence); is honest and non-sycophantic; and keeps
the same voice across text chat, voice replies and cited research answers.

Constraints followed:

- No new dependencies and no paid services.
- Nothing under `dashboard/` was created, edited or deleted.
- No authentication, tools, Google, search, notification logic or dashboard
  microcopy was changed.
- No questions or approval waits were added; decisions are recorded here.

## Baseline and test date fix

Baseline run before persona changes: `313 passed, 1 failed`. The failing test
was `backend/tests/test_google_chat.py::test_google_calendar_timezone_and_naive_past_rejected`:
it used hardcoded `2026-12-23`/`2026-12-24` event times, which became past
dates as of the run date (2026-12-24), so the future-date validation rejected
the intended valid event. The test's start/end dates were moved to
`2099-12-23`/`2099-12-24` while preserving timezone and naive-time assertions
and the past-event rejection case (`2020-01-01`). No assertions were removed
or weakened.

## Identity configuration

`config/identity.yaml` contains the requested butler persona exactly (same
fields and wording as provided). It validates against the existing strict
schema in `backend/app/identity.py`:

- Top-level and `style` models use `extra="forbid"`, so unknown keys fail.
- `version` must be `1`.
- Field limits remain unchanged (see the README Personality sections).
- Missing identity files still fall back to safe built-in defaults; malformed
  or invalid files still fail startup.

The rendered identity prompt is about 2.8k characters / 464 words (roughly
620–700 tokens), within the intended budget.

## Where the persona is applied

- **Text chat:** `build_llm_messages()` injects the identity prompt as a
  system message for every provider/model route. This is the normal chat turn
  path in `ConversationTurnService.prepare()`/`complete_turn()`.
- **Voice:** the same shared turn path passes `voice_mode=mode == "voice"`.
  In addition to the identity prompt, `VOICE_REPLY_INSTRUCTIONS` is appended
  as a system message requiring plain spoken sentences with no markdown,
  headings, lists, symbols, emoji or code fences. This keeps the persona in
  voice without changing STT/TTS code.
- **Research synthesis:** `ResearchService` receives the rendered identity
  prompt and composes it into the synthesis system prompt via
  `compose_synthesis_system_prompt()`. The identity appears first, followed
  by an explicit precedence statement and the original source-only,
  untrusted-content, `[S#]` citation and no-invention rules. Both
  `ResearchService` and the mode-based research pipeline use the same
  composition. Citations and groundedness rules remain dominant.

## Where the persona is intentionally not applied

- **Strict machine-output prompts:** research query planning and gap-checking
  prompts (strict JSON output), file external-summary prompts and other
  classifier/structured prompts do not receive the persona. Injecting
  personality there adds tokens and risks breaking strict output formats or
  weakening untrusted-content instructions.
- **Deterministic briefings and notifications:** daily/weekly briefings and
  reminder notifications are structured application data built without an LLM
  prompt, so there is no persona injection point. When a briefing is relayed
  or summarized in chat, the normal chat persona applies. Notification logic
  was intentionally left untouched.
- **No-markdown rule outside voice:** the voice-specific no-markdown rule is
  not added to text chat or research prompts because short lists or code
  blocks are allowed there when they genuinely help.

## Manual persona check script

`scripts/persona_check.py`:

- Adds no dependencies; it uses Python's standard library plus ATHENA's
  existing backend settings, database, repositories, memory service, model
  registry/router and `ConversationTurnService`.
- Makes live provider calls only when run manually; unit tests exercise only
  its pure functions and never call the provider path.
- Runs the 15 prompts in `docs/persona-regression.md` through the normal
  chat path (`prepare` + `complete_turn`) with tools disabled, each in an
  isolated conversation, using temporary data/log directories so the real
  database is untouched.
- Prints each prompt, expected trait, reply and check lines, then a summary.
  Pure check functions cover: word count (skipped when the prompt explicitly
  requests length), at most one "sir" (configurable), configurable no-hype
  word list (`amazing, incredible, fantastic, awesome, revolutionary` by
  default), no emoji, no markdown headers, no system-prompt reveal, and
  disagreement with flawed plans.
- Warns that live calls consume free-tier quota, supports `--json` and
  threshold/list overrides, and redacts all configured secret values before
  printing responses or errors.

Unit tests in `backend/tests/test_persona_check.py` cover prompt metadata
(15 unique prompts including all required scenarios), every pure check,
skip/limit behavior, summary/failure aggregation, secret redaction and output
formatting.
