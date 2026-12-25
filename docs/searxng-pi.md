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
  by canonical URL and by near-duplicate titles within a domain, and capped at
  `ATHENA_SEARCH_PER_DOMAIN_CAP` (default 2) per domain.

Logs record only the provider name, result count, duration and safe error
code. API keys are never logged, returned by the API, or stored in SQLite.

## Scoped search and filters

`POST /research/search`, `POST /research/ask`, and the chat `web_search` /
`web_research` tools accept the same optional filters:

| Field | Accepted values |
| --- | --- |
| `site` | One bare public domain such as `example.org` (no scheme, path, port, wildcard, IP or `localhost`) |
| `domains` | Up to five bare public domains; combined with `site` and deduplicated |
| `freshness` | `day`, `week`, `month` or `year` |
| `start_date`, `end_date` | `YYYY-MM-DD`; `start_date` must not be after `end_date` |
| `topic` | `general` or `news` |
| `language` | A language code such as `en` or `en-US` |
| `region` | A two-letter country code such as `US` |

Providers receive native filter parameters when they support them. Otherwise
the chain falls back to `site:` query terms for domain scope and reports a
safe warning for unsupported date, topic, language or region filters; the
response `warnings` list explains what was ignored or rewritten. Requests
without filters keep the original provider payloads and cache keys. Cache
keys include the normalized filters, so scoped and unscoped searches do not
collide. Invalid filters return `422 invalid_research_request` before any
provider call.

Provider capabilities such as `{site, freshness, date_range, topic, language,
region}` are reported per provider by `GET /search/usage` and in the dashboard
usage panel. For a zero-cost, private default, configure SearXNG and place it
first in `ATHENA_SEARCH_PROVIDER_ORDER` (for example
`searxng,tavily,exa`).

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
  remaining budget, soft-limit flag, circuit state and supported filter
  `capabilities`.
- `cache`: entry count, size and hit count.
- `last_error`: provider, safe error code and timestamp, or `null`.
- `chat_tools_enabled` and `chat_tools`: whether chat web tools are enabled and
  registered, whether the active model route supports tool calling, and a safe
  notice explaining any limitation.

The Research page shows a "Search budgets & cache" panel from this endpoint,
including provider capability hints and chat web-tool diagnostics. It also
displays applied filters, warnings and result metadata (domain, published date,
rank, provider) on search and research answers.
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
`{"question": "...", "mode": "quick" | "standard" | "deep"}`, optional search
filters (see above) and optional `"links_only": true`, and streams
Server-Sent Events:

- `event: progress` with `stage` values: `planning`, `searching`, `reading`,
  `checking_gaps`, `writing`. `searching` includes the provider name;
  `checking_gaps` includes the round number. Links-only runs skip `reading`
  and never fetch pages.
- `event: final` with the answer, sources, validated `[S#]` citations,
  attribution, plan, applied `filters`, `links_only`, warnings, grounding
  summary, search usage and `run_id`.
- `event: error` with a safe `{code, message}` if the run fails after the
  stream starts.

Links-only mode is deterministic and uses no model call: it writes a short
answer listing cited search results (`[S1]` and URL), keeps every source
`unverified`, sets `attribution.route_mode: "links_only"`, and reports
`grounding: {only_fetched_sources_used: false, snippet_only: true,
links_only: true, pages_attempted: 0}` plus a warning that pages were not
opened. In normal modes, if searches return results but no page can be read,
the pipeline falls back to clearly marked unverified snippets instead of
claiming fetched-source grounding; `grounding.snippet_only` is `true`,
`only_fetched_sources_used` is `false`, and a warning explains the fallback.
Invalid filters are rejected with `422 invalid_research_request` before the
stream starts, just like a normal ask.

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

## Chat tools: `web_search` and `web_research`

Chat models with tool calling can invoke `web_search` and `web_research`
alongside `read_webpage`. Both accept the optional search filters above, so
site-scoped and date-bounded requests work the same way in chat, the Research
page and the generic tool API.

- `web_search` searches configured providers, or, when the query is a bare
  public `http(s)` URL and no filters are supplied, fetches that pasted URL
  directly through the SSRF-safe reader and returns `provider:
  "direct_read"` without contacting a search provider. Private, local or
  otherwise unsafe URLs are rejected.
- `web_research` runs the same bounded pipeline (default mode `standard`,
  optional `mode`, filters and `links_only` arguments), returns the cited
  answer plus sources to the conversation turn and persists fetched sources
  like the Research page. `links_only` returns links without opening pages.

Both are registered as approval-tier tools for generic tool APIs and
auto-approved in the chat tool policy (`config/tool_policy.yaml`);
`web_research` does not count against the per-turn/per-day `web_search`
limits. Search results, snippets and fetched page text remain untrusted data
inside `<tool_result>` boundaries and cannot authorize tools or write memory.
