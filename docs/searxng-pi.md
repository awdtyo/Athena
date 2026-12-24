# Search providers, budgets and the research pipeline

ATHENA keeps web search on zero-cost/free-tier options. Nothing in this guide
requires a paid service, and no feature should be configured in a way that can
bill a card. Re-check current provider documentation, free-tier limits and
data-handling terms in each account console before sending real queries.

## Provider order and fallback

Search providers are tried in `ATHENA_SEARCH_PROVIDER_ORDER` order, which
defaults to `tavily,exa,searxng`. The legacy `ATHENA_SEARCH_PROVIDER`
selector (`tavily` or `brave`) is still accepted; choosing `brave` places
`brave` first in the effective order.

- **Tavily** (`ATHENA_TAVILY_API_KEY`, monthly budget 1000): default first
  provider. Basic search with `include_answer`/`include_raw_content` off.
- **Exa** (`ATHENA_EXA_API_KEY`, monthly budget 1000): `POST
  https://api.exa.ai/search` with `x-api-key`/Bearer auth, `numResults`,
  `type: "auto"` and highlight contents.
- **SearXNG** (`ATHENA_SEARXNG_URL`, unlimited by default): self-hosted JSON
  endpoint on a loopback or private address only. No key is stored.
- **Brave** (`ATHENA_BRAVE_SEARCH_API_KEY`): kept for users who already have a
  key, but **not in the default order**. Brave's free tier requires a card on
  file, so do not enable it unless you explicitly accept that. Select it with
  `ATHENA_SEARCH_PROVIDER=brave` or add it to the provider order.

Fallback behavior:

- A provider that is not configured is skipped.
- When a provider fails with a retryable error (rate limit, timeout, upstream
  error), the chain tries the next configured provider. Authentication failures
  skip the rest of that provider but still try other providers.
- A circuit breaker opens for a provider after
  `ATHENA_SEARCH_CIRCUIT_FAILURE_THRESHOLD` consecutive failures (default 3)
  for `ATHENA_SEARCH_CIRCUIT_COOLDOWN_SECONDS` (default 60). Success resets it.
- Monthly budgets are soft-stopped at 90%: a provider stops being selected once
  usage reaches 90% of its monthly budget. Set a budget to `0` to disable the
  cap (the default for SearXNG).
- Results are normalized (tracking query parameters stripped), deduplicated
  by canonical URL and capped at `ATHENA_SEARCH_PER_DOMAIN_CAP` (default 2)
  per domain.

Logs record only the provider name, result count, duration and safe error
code. API keys are never logged, returned by the API, or stored in SQLite.

## Search and page caches

- Successful searches are cached in SQLite for
  `ATHENA_SEARCH_CACHE_TTL_MINUTES` (default 360), or
  `ATHENA_SEARCH_CACHE_RECENCY_TTL_MINUTES` (default 15) for recent-news
  queries. Failed searches are negatively cached for
  `ATHENA_SEARCH_NEGATIVE_CACHE_SECONDS` (default 60).
- Fetched pages are cached for `ATHENA_PAGE_CACHE_TTL_HOURS` (default 24) and
  still go through the SSRF-safe `WebFetcher`.
- Cache size is bounded by `ATHENA_SEARCH_CACHE_MAX_ENTRIES` and
  `ATHENA_SEARCH_CACHE_MAX_VALUE_CHARS`.
- Set `ATHENA_SEARCH_CACHE_BYPASS=true` to skip search cache reads.

## Search usage endpoint

`GET /search/usage` (session-authenticated) returns:

- `order`: effective provider order.
- `configured`: whether at least one provider is configured.
- `providers`: per-provider configured state, monthly budget, day/month usage,
  remaining budget, soft-limit flag and circuit state.
- `cache`: entry count, size and hit count.
- `last_error`: provider, safe error code and timestamp, or `null`.

The Research page shows a "Search budgets & cache" panel from this endpoint.
`scripts/check_search.py` prints the same information without secrets:

```bash
.venv/bin/python scripts/check_search.py
.venv/bin/python scripts/check_search.py --json
# Optional live probe (uses one provider request):
.venv/bin/python scripts/check_search.py --probe --query "example query"
```

If no provider is configured, search/research asks return the message:
`No search provider configured: add ATHENA_TAVILY_API_KEY; the Groq key is
only for the language model.`

## SearXNG on the Raspberry Pi (optional, free)

SearXNG can run locally on the Pi (or on a private host on your tailnet) and
has no API key or per-query cost. ATHENA only accepts a SearXNG URL that is
`http`/`https` on a loopback or private address (`127.0.0.1`, `localhost`,
`::1`, RFC1918, ULA or link-local). Credentials, query strings, fragments and
path traversal are rejected.

1. Install SearXNG using its official Docker or Python setup on the Pi/host.
2. Enable the JSON output format in SearXNG's `settings.yml`:

   ```yaml
   search:
     formats:
       - html
       - json
   ```

3. Bind SearXNG to loopback (for example `127.0.0.1:8888`) and keep it off the
   public internet. Do not expose it through a public URL, Funnel or router
   port forward.
4. Set the base URL in ATHENA's gitignored `.env` (no query/fragment/path
   traversal):

   ```dotenv
   ATHENA_SEARXNG_URL=http://127.0.0.1:8888
   ATHENA_SEARCH_PROVIDER_ORDER=searxng,tavily,exa
   ```

   ATHENA appends `/search?q=...&format=json&language=en` to this base URL.
   On a sub-path deployment include only the prefix, for example
   `http://127.0.0.1:8080/searxng` (not `.../search`).
5. Restart ATHENA and check the result:

   ```bash
   .venv/bin/python scripts/check_search.py
   .venv/bin/python scripts/check_search.py --probe
   ```

If SearXNG runs in Docker with a published port on `127.0.0.1`, it is still a
loopback base URL to ATHENA. SearXNG may itself rate-limit upstream engines;
those failures surface as safe search errors and fall back to the next
provider.

## Mode-based research asks (SSE)

`POST /research/ask` (session-authenticated) takes
`{"question": "...", "mode": "quick" | "standard" | "deep"}` and streams
Server-Sent Events:

- `event: progress` with `stage` values: `planning`, `searching`, `reading`,
  `checking_gaps`, `writing`. `searching` includes the provider name;
  `checking_gaps` includes the round number.
- `event: final` with the answer, sources, validated `[S#]` citations,
  attribution, plan, grounding summary, search usage and `run_id`.
- `event: error` with a safe `{code, message}` if the run fails after the
  stream starts.

Every valid configured ask is persisted as a research run (`running`, then
`completed`, `failed` or `cancelled`; a client disconnect/cancel marks it
cancelled). `GET /research/runs` lists newest-first summaries (`limit`/`offset`)
without answer/source details, and `GET /research/runs/{id}` returns the safe
saved detail for reopening. Stored run sources never include raw extracted page
text; failed runs keep only a safe error code/message, never secrets or raw
exception text. The question is stored locally for history but is not logged.

If no search provider is configured, the endpoint returns `503` JSON with code
`search_not_configured` and the exact message above instead of opening a
stream.

Modes and defaults (all configurable via the `ATHENA_RESEARCH_*` settings):

| Mode | Searches | Pages read | Gap rounds | Planner |
| --- | --- | --- | --- | --- |
| `quick` | 1 | 3 | 0 | No |
| `standard` (default) | 4 | 4 | 1 | Yes |
| `deep` | 8 | 8 | 2 | Yes |

- The planner uses task category `research_planning` (today's date is added
  to the prompt) and must return strict JSON
  `{"queries": [2-4 strings], "recency": bool}`. Invalid planner output falls
  back safely.
- Searches from all queries are merged with Reciprocal Rank Fusion (RRF);
  pages are read concurrently (3 by default) through the SSRF-safe fetcher.
- Passages are selected with a BM25-style score (3 per source, 1200 chars by
  default) and wrapped as untrusted source excerpts. Sentinel-like markers in
  untrusted titles, URLs and excerpts are escaped so page content cannot forge
  an end-of-untrusted-data boundary.
- Synthesis uses `research_analysis` with a separate output budget
  (`ATHENA_LLM_MAX_OUTPUT_TOKENS_RESEARCH`, default 2048). If a request is
  too large, untrusted source blocks are shrunk to fit
  `ATHENA_RESEARCH_MAX_INPUT_TOKENS` (chars/4 estimator), retried once at half
  the budget, then the router falls back to the next eligible model. System
  rules, the question and the user's own text are never shrunk.
- Research answers are plain text with `[S#]` citation markers; the dashboard
  renders them as plain text (no HTML injection) with sourced cards and a
  usage panel.
- Optional per-model registry fields in `config/models.yaml`:
  `max_input_tokens` (256–2,000,000) and `max_output_tokens_research`
  (64–32,768). `groq-gpt-oss-20b` is configured with
  `request_params: {reasoning_effort: low}` and the `research_planning` task.

## Chat tool: `web_research`

Chat models with tool calling can invoke `web_research` alongside
`web_search` and `read_webpage`. It runs the same bounded pipeline (default
mode `standard`, optional `mode` argument), returns the cited answer plus
sources to the conversation turn and persists fetched sources like the
Research page. It is registered as an approval-tier tool for generic tool
APIs and auto-approved in the chat tool policy (`config/tool_policy.yaml`),
and it does not count against the per-turn/per-day `web_search` limits.
