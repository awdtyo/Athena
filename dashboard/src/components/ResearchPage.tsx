import { useId, useState } from 'react';
import type { FormEvent } from 'react';
import type {
  ResearchAskInput,
  ResearchAskProgressEvent,
  ResearchAskResponse,
  ResearchFilterInput,
  ResearchFilters,
  ResearchFreshness,
  ResearchMode,
  ResearchRunDetail,
  ResearchRunStatus,
  ResearchRunSummary,
  ResearchSearchInput,
  ResearchSearchResponse,
  ResearchSource,
  ResearchSourceStatus,
  ResearchStatusResponse,
  ResearchSynthesisResponse,
  ResearchTopic,
  SearchUsageResponse,
} from '../api/types';
import type { LoadStatus } from '../hooks/useAthenaApp';
import { fullTimestamp } from '../lib/time';
import { CitationPill, CitationText } from './CitationPill';
import { InlineEmpty, InlineError, NoticeBanner } from './Feedback';
import { OrbIndicator, type OrbActivity } from './OrbIndicator';
import { SourceList } from './SourceList';
import {
  AlertIcon,
  CloseIcon,
  ExternalLinkIcon,
  ResearchIcon,
  RefreshIcon,
  ShieldIcon,
} from './Icons';

const SOURCE_STATUS_LABELS: Record<ResearchSourceStatus, string> = {
  unverified: 'Unverified snippet',
  fetched: 'Fetched & extracted',
  failed: 'Fetch failed',
};

const SOURCE_FILTER_OPTIONS: Array<{
  value: ResearchSourceStatus | '';
  label: string;
}> = [
  { value: '', label: 'All sources' },
  { value: 'fetched', label: 'Fetched' },
  { value: 'unverified', label: 'Unverified' },
  { value: 'failed', label: 'Failed' },
];

const RESEARCH_MODE_OPTIONS: Array<{
  value: ResearchMode;
  label: string;
  description: string;
}> = [
  {
    value: 'quick',
    label: 'Quick',
    description: 'One search, up to 3 pages, no planner.',
  },
  {
    value: 'standard',
    label: 'Standard',
    description: 'Up to 4 searches, 4 pages and one gap-check round.',
  },
  {
    value: 'deep',
    label: 'Deep',
    description: 'Up to 8 searches, 8 pages and two gap-check rounds.',
  },
];

const PROGRESS_STAGE_LABELS: Record<
  ResearchAskProgressEvent['stage'],
  string
> = {
  planning: 'Planning',
  searching: 'Searching',
  reading: 'Reading',
  checking_gaps: 'Checking gaps',
  writing: 'Writing',
};

const RESEARCH_STAGE_ORDER: ResearchAskProgressEvent['stage'][] = [
  'planning',
  'searching',
  'reading',
  'checking_gaps',
  'writing',
];

const STAGE_ORB_ACTIVITY: Record<
  ResearchAskProgressEvent['stage'],
  OrbActivity
> = {
  planning: 'thinking',
  searching: 'searching',
  reading: 'reading',
  checking_gaps: 'thinking',
  writing: 'generating',
};

const RUN_STATUS_LABELS: Record<ResearchRunStatus, string> = {
  running: 'Running',
  completed: 'Completed',
  failed: 'Failed',
  cancelled: 'Cancelled',
};

const FRESHNESS_OPTIONS: Array<{ value: ResearchFreshness; label: string }> = [
  { value: 'day', label: 'Past day' },
  { value: 'week', label: 'Past week' },
  { value: 'month', label: 'Past month' },
  { value: 'year', label: 'Past year' },
];

const TOPIC_OPTIONS: Array<{ value: ResearchTopic; label: string }> = [
  { value: 'general', label: 'General' },
  { value: 'news', label: 'News' },
];

const CAPABILITY_LABELS: Array<
  [keyof NonNullable<SearchUsageResponse['providers'][number]['capabilities']>, string]
> = [
  ['site', 'site/domain'],
  ['freshness', 'freshness'],
  ['date_range', 'date range'],
  ['topic', 'topic'],
  ['language', 'language'],
  ['region', 'region'],
];

interface FilterDraft {
  site: string;
  domains: string;
  freshness: '' | ResearchFreshness;
  startDate: string;
  endDate: string;
  topic: '' | ResearchTopic;
  language: string;
  region: string;
}

const EMPTY_FILTER_DRAFT: FilterDraft = {
  site: '',
  domains: '',
  freshness: '',
  startDate: '',
  endDate: '',
  topic: '',
  language: '',
  region: '',
};

function buildResearchFilters(draft: FilterDraft): ResearchFilterInput {
  const filters: ResearchFilterInput = {};
  const site = draft.site.trim();
  if (site) {
    filters.site = site;
  }
  const domains = draft.domains
    .split(/[,\s]+/)
    .map((item) => item.trim())
    .filter(Boolean);
  if (domains.length > 0) {
    filters.domains = domains;
  }
  if (draft.freshness) {
    filters.freshness = draft.freshness;
  }
  if (draft.startDate) {
    filters.start_date = draft.startDate;
  }
  if (draft.endDate) {
    filters.end_date = draft.endDate;
  }
  if (draft.topic) {
    filters.topic = draft.topic;
  }
  const language = draft.language.trim();
  if (language) {
    filters.language = language;
  }
  const region = draft.region.trim();
  if (region) {
    filters.region = region;
  }
  return filters;
}

function activeFilterSummary(filters?: ResearchFilters | null): string {
  if (!filters) {
    return '';
  }
  const parts: string[] = [];
  if (filters.domains.length > 0) {
    parts.push(`site ${filters.domains.join(', ')}`);
  }
  if (filters.freshness) {
    parts.push(`freshness ${filters.freshness}`);
  }
  if (filters.start_date) {
    parts.push(`from ${filters.start_date}`);
  }
  if (filters.end_date) {
    parts.push(`to ${filters.end_date}`);
  }
  if (filters.topic) {
    parts.push(`topic ${filters.topic}`);
  }
  if (filters.language) {
    parts.push(`language ${filters.language}`);
  }
  if (filters.region) {
    parts.push(`region ${filters.region}`);
  }
  return parts.length > 0 ? `Applied filters: ${parts.join(' · ')}.` : '';
}

function groundingBadge(
  grounding: ResearchAskResponse['grounding'],
): { label: string; className: string } {
  if (grounding.links_only) {
    return {
      label: 'Links only — pages not opened',
      className: 'badge badge--warning',
    };
  }
  if (grounding.snippet_only || !grounding.only_fetched_sources_used) {
    return {
      label: 'Unverified snippets only',
      className: 'badge badge--warning',
    };
  }
  return { label: 'Fetched sources only', className: 'badge badge--ok' };
}

interface ResearchFilterFieldsProps {
  idPrefix: string;
  draft: FilterDraft;
  onChange: (draft: FilterDraft) => void;
  disabled?: boolean;
}

function ResearchFilterFields({
  idPrefix,
  draft,
  onChange,
  disabled = false,
}: ResearchFilterFieldsProps) {
  const update = (patch: Partial<FilterDraft>) =>
    onChange({ ...draft, ...patch });
  return (
    <div className="p6-filter-grid">
      <label className="memory-field" htmlFor={`${idPrefix}-site`}>
        <span>Site or domain</span>
        <input
          id={`${idPrefix}-site`}
          className="memory-input"
          type="text"
          value={draft.site}
          maxLength={253}
          placeholder="example.org"
          onChange={(event) => update({ site: event.target.value })}
          disabled={disabled}
        />
      </label>
      <label className="memory-field" htmlFor={`${idPrefix}-domains`}>
        <span>Additional domains</span>
        <input
          id={`${idPrefix}-domains`}
          className="memory-input"
          type="text"
          value={draft.domains}
          placeholder="one.org, two.org"
          onChange={(event) => update({ domains: event.target.value })}
          disabled={disabled}
        />
      </label>
      <label className="memory-field" htmlFor={`${idPrefix}-freshness`}>
        <span>Freshness</span>
        <select
          id={`${idPrefix}-freshness`}
          className="intel-select"
          value={draft.freshness}
          onChange={(event) =>
            update({ freshness: event.target.value as '' | ResearchFreshness })
          }
          disabled={disabled}
        >
          <option value="">Any time</option>
          {FRESHNESS_OPTIONS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      </label>
      <label className="memory-field" htmlFor={`${idPrefix}-start`}>
        <span>Start date</span>
        <input
          id={`${idPrefix}-start`}
          className="memory-input"
          type="date"
          value={draft.startDate}
          onChange={(event) => update({ startDate: event.target.value })}
          disabled={disabled}
        />
      </label>
      <label className="memory-field" htmlFor={`${idPrefix}-end`}>
        <span>End date</span>
        <input
          id={`${idPrefix}-end`}
          className="memory-input"
          type="date"
          value={draft.endDate}
          onChange={(event) => update({ endDate: event.target.value })}
          disabled={disabled}
        />
      </label>
      <label className="memory-field" htmlFor={`${idPrefix}-topic`}>
        <span>Topic</span>
        <select
          id={`${idPrefix}-topic`}
          className="intel-select"
          value={draft.topic}
          onChange={(event) =>
            update({ topic: event.target.value as '' | ResearchTopic })
          }
          disabled={disabled}
        >
          <option value="">Default</option>
          {TOPIC_OPTIONS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      </label>
      <label className="memory-field" htmlFor={`${idPrefix}-language`}>
        <span>Language</span>
        <input
          id={`${idPrefix}-language`}
          className="memory-input"
          type="text"
          value={draft.language}
          maxLength={16}
          placeholder="en, en-US"
          onChange={(event) => update({ language: event.target.value })}
          disabled={disabled}
        />
      </label>
      <label className="memory-field" htmlFor={`${idPrefix}-region`}>
        <span>Region</span>
        <input
          id={`${idPrefix}-region`}
          className="memory-input"
          type="text"
          value={draft.region}
          maxLength={2}
          placeholder="US"
          onChange={(event) => update({ region: event.target.value })}
          disabled={disabled}
        />
      </label>
    </div>
  );
}

function sourceStatusBadge(status: ResearchSourceStatus): string {
  if (status === 'fetched') {
    return 'badge badge--ok';
  }
  if (status === 'failed') {
    return 'badge badge--danger';
  }
  return 'badge badge--warning';
}

function runStatusBadge(status: ResearchRunStatus): string {
  if (status === 'completed') {
    return 'badge badge--ok';
  }
  if (status === 'failed') {
    return 'badge badge--danger';
  }
  return 'badge badge--warning';
}

function SourceLink({ source }: { source: ResearchSource }) {
  return (
    <a
      className="p6-source-link"
      href={source.url}
      target="_blank"
      rel="noopener noreferrer"
    >
      <ExternalLinkIcon size={13} />
      <span>{source.title || source.url}</span>
    </a>
  );
}

interface ResearchPageProps {
  statusInfo: ResearchStatusResponse | null;
  status: LoadStatus;
  statusError: string | null;
  actionError: string | null;
  sources: ResearchSource[];
  sourcesTotal: number;
  sourcesStatus: LoadStatus;
  sourcesError: string | null;
  filter: ResearchSourceStatus | '';
  searchResult: ResearchSearchResponse | null;
  isSearching: boolean;
  readingUrl: string | null;
  selectedSource: ResearchSource | null;
  detailStatus: LoadStatus;
  detailError: string | null;
  selectedSourceIds: string[];
  synthesis: ResearchSynthesisResponse | null;
  isSynthesizing: boolean;
  mode: ResearchMode;
  askResult: ResearchAskResponse | null;
  askProgress: ResearchAskProgressEvent | null;
  askError: string | null;
  isAsking: boolean;
  runs: ResearchRunSummary[];
  runsTotal: number;
  runsStatus: LoadStatus;
  runsError: string | null;
  openedRun: ResearchRunDetail | null;
  openingRunId: string | null;
  onRefreshRuns: () => void;
  onOpenRun: (runId: string) => Promise<void> | void;
  searchUsage: SearchUsageResponse | null;
  searchUsageStatus: LoadStatus;
  searchUsageError: string | null;
  onModeChange: (mode: ResearchMode) => void;
  onClearAskError: () => void;
  onAsk: (input: ResearchAskInput) => Promise<unknown>;
  onCancelAsk: () => void;
  onRefreshUsage: () => void;
  onFilterChange: (status: ResearchSourceStatus | '') => void;
  onClearActionError: () => void;
  onRefreshStatus: () => void;
  onRefreshSources: () => void;
  onSearch: (input: ResearchSearchInput) => Promise<unknown>;
  onReadUrl: (url: string) => Promise<unknown>;
  onSelectSource: (sourceId: string) => Promise<void> | void;
  onClearSelectedSource: () => void;
  onToggleSourceSelection: (sourceId: string) => void;
  onSynthesize: (question: string) => Promise<unknown>;
}

export function ResearchPage({
  statusInfo,
  status,
  statusError,
  actionError,
  sources,
  sourcesTotal,
  sourcesStatus,
  sourcesError,
  filter,
  searchResult,
  isSearching,
  readingUrl,
  selectedSource,
  detailStatus,
  detailError,
  selectedSourceIds,
  synthesis,
  isSynthesizing,
  mode,
  askResult,
  askProgress,
  askError,
  isAsking,
  runs,
  runsTotal,
  runsStatus,
  runsError,
  openedRun,
  openingRunId,
  onRefreshRuns,
  onOpenRun,
  searchUsage,
  searchUsageStatus,
  searchUsageError,
  onModeChange,
  onClearAskError,
  onAsk,
  onCancelAsk,
  onRefreshUsage,
  onFilterChange,
  onClearActionError,
  onRefreshStatus,
  onRefreshSources,
  onSearch,
  onReadUrl,
  onSelectSource,
  onClearSelectedSource,
  onToggleSourceSelection,
  onSynthesize,
}: ResearchPageProps) {
  const queryId = useId();
  const maxResultsId = useId();
  const urlId = useId();
  const questionId = useId();
  const askId = useId();
  const askModeId = useId();
  const askFiltersId = useId();
  const searchFiltersId = useId();
  const [query, setQuery] = useState('');
  const [maxResults, setMaxResults] = useState('5');
  const [url, setUrl] = useState('');
  const [urlError, setUrlError] = useState<string | null>(null);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [question, setQuestion] = useState('');
  const [askQuestion, setAskQuestion] = useState('');
  const [askInputError, setAskInputError] = useState<string | null>(null);
  const [askFilters, setAskFilters] = useState<FilterDraft>({
    ...EMPTY_FILTER_DRAFT,
  });
  const [askLinksOnly, setAskLinksOnly] = useState(false);
  const [searchFilters, setSearchFilters] = useState<FilterDraft>({
    ...EMPTY_FILTER_DRAFT,
  });

  const handleAsk = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const cleaned = askQuestion.trim();
    if (!cleaned) {
      setAskInputError('Enter a research question first.');
      return;
    }
    setAskInputError(null);
    await onAsk({
      question: cleaned,
      mode,
      ...buildResearchFilters(askFilters),
      ...(askLinksOnly ? { links_only: true } : {}),
    });
  };

  const handleSearch = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const cleaned = query.trim();
    if (!cleaned) {
      setSearchError('Enter a search query first.');
      return;
    }
    const parsedMax = Number(maxResults);
    if (
      !Number.isInteger(parsedMax) ||
      parsedMax < 1 ||
      parsedMax > 10
    ) {
      setSearchError('Maximum results must be a whole number from 1 to 10.');
      return;
    }
    setSearchError(null);
    await onSearch({
      query: cleaned,
      max_results: parsedMax,
      ...buildResearchFilters(searchFilters),
    });
  };

  const handleReadUrl = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const cleaned = url.trim();
    if (!cleaned) {
      setUrlError('Enter an http(s) URL to open.');
      return;
    }
    setUrlError(null);
    const result = await onReadUrl(cleaned);
    if (result) {
      setUrl('');
    }
  };

  return (
    <section
      className="intelligence-view content-page p6-page"
      aria-labelledby="research-heading"
    >
      <div className="intelligence-inner">
        <header className="intelligence-header">
          <div>
            <p className="eyebrow">Source-linked web research</p>
            <h1 id="research-heading">Research</h1>
            <p className="intelligence-lede">
              Search the web, fetch and extract selected pages, then synthesize
              only from pages that were successfully read. Search snippets stay
              unverified until a page is opened.
            </p>
          </div>
          <div className="memory-header-actions">
            <button
              type="button"
              className="button button--small"
              onClick={onRefreshStatus}
            >
              <RefreshIcon size={14} />
              Refresh status
            </button>
            <button
              type="button"
              className="button button--small"
              onClick={onRefreshSources}
            >
              <RefreshIcon size={14} />
              Refresh sources
            </button>
          </div>
        </header>

        {actionError && (
          <div className="intel-action-error" role="alert">
            <AlertIcon size={17} />
            <p>{actionError}</p>
            <button
              type="button"
              className="icon-button icon-button--small"
              onClick={onClearActionError}
              aria-label="Dismiss research error"
            >
              <CloseIcon size={15} />
            </button>
          </div>
        )}

        <section className="intel-section" aria-labelledby="provider-heading">
          <header className="intel-section-head">
            <h2 id="provider-heading">Search provider</h2>
            <p>
              Search queries are sent only to the configured provider when you run
              a search. Page content is always treated as untrusted.
            </p>
          </header>

          {status === 'loading' && !statusInfo && (
            <div
              className="intelligence-loading"
              role="status"
              aria-label="Loading research status"
            >
              <span className="skeleton intelligence-skeleton" />
              <span className="skeleton intelligence-skeleton intelligence-skeleton--short" />
            </div>
          )}

          {status === 'error' && !statusInfo && (
            <InlineError
              title="Could not load research status"
              message={statusError ?? 'Try again in a moment.'}
              onRetry={onRefreshStatus}
            />
          )}

          {statusInfo && (
            <div className="p6-card">
              <div className="p6-card-head">
                <div>
                  <h3>Provider: {statusInfo.provider}</h3>
                  <p className="p6-card-copy">{statusInfo.privacy_note}</p>
                </div>
                <div className="badge-row">
                  <span
                    className={`badge ${
                      statusInfo.configured ? 'badge--ok' : 'badge--warning'
                    }`}
                  >
                    {statusInfo.configured ? 'Configured' : 'Not configured'}
                  </span>
                  <span className="badge">
                    Max {statusInfo.search_max_results} results
                  </span>
                </div>
              </div>
              <dl className="p6-stats">
                <div>
                  <dt>Total sources</dt>
                  <dd>{statusInfo.counts.total}</dd>
                </div>
                <div>
                  <dt>Fetched</dt>
                  <dd>{statusInfo.counts.fetched}</dd>
                </div>
                <div>
                  <dt>Unverified</dt>
                  <dd>{statusInfo.counts.unverified}</dd>
                </div>
                <div>
                  <dt>Failed</dt>
                  <dd>{statusInfo.counts.failed}</dd>
                </div>
              </dl>
              {statusInfo.notice && (
                <p className="p6-inline-note">{statusInfo.notice}</p>
              )}
              {!statusInfo.configured && (
                <NoticeBanner
                  tone="warning"
                  title="Search provider not configured"
                  message="Add a search provider API key to the backend environment to enable live web search. You can still open direct URLs below."
                  icon={<ShieldIcon size={18} />}
                />
              )}
            </div>
          )}
        </section>

        <section className="intel-section" aria-labelledby="ask-heading">
          <header className="intel-section-head">
            <h2 id="ask-heading">Ask research</h2>
            <p>
              Run a bounded multi-step research pipeline: plan queries, search
              configured providers, read public pages, check gaps, and write a
              cited answer. Progress updates stream live.
            </p>
          </header>
          <form
            className="memory-form"
            aria-label="Ask research form"
            onSubmit={(event) => void handleAsk(event)}
          >
            <label className="memory-field" htmlFor={askId}>
              <span>Research question</span>
              <textarea
                id={askId}
                className="memory-textarea"
                value={askQuestion}
                rows={3}
                maxLength={2000}
                placeholder="Synthetic example: how do focus techniques affect study sessions?"
                onChange={(event) => setAskQuestion(event.target.value)}
                disabled={isAsking}
              />
            </label>
            <label className="memory-field" htmlFor={askModeId}>
              <span>Research mode</span>
              <select
                id={askModeId}
                className="intel-select"
                value={mode}
                onChange={(event) =>
                  onModeChange(event.target.value as ResearchMode)
                }
                disabled={isAsking}
              >
                {RESEARCH_MODE_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label} — {option.description}
                  </option>
                ))}
              </select>
            </label>
            <fieldset className="p6-filter-fieldset">
              <legend>Optional search filters</legend>
              <ResearchFilterFields
                idPrefix={askFiltersId}
                draft={askFilters}
                onChange={setAskFilters}
                disabled={isAsking}
              />
            </fieldset>
            <label className="p6-checkbox">
              <input
                type="checkbox"
                checked={askLinksOnly}
                onChange={(event) => setAskLinksOnly(event.target.checked)}
                disabled={isAsking}
              />
              <span>
                Links only — return search results without opening pages
              </span>
            </label>
            <p className="memory-form-hint">
              External page text is untrusted and is never written to long-term
              memory. Answers use [S#] citation markers tied to fetched sources.
              If no page can be read, the answer falls back to clearly marked
              unverified snippets; links-only results are never opened.
            </p>
            <div className="memory-form-actions">
              <button
                type="submit"
                className="button button--small button--primary"
                disabled={isAsking}
              >
                {isAsking ? 'Researching…' : 'Run research'}
              </button>
              {isAsking && (
                <button
                  type="button"
                  className="button button--small"
                  onClick={onCancelAsk}
                >
                  Cancel
                </button>
              )}
            </div>
            {askInputError && (
              <p className="memory-form-error" role="alert">
                {askInputError}
              </p>
            )}
          </form>

          {askError && (
            <div className="intel-action-error" role="alert">
              <AlertIcon size={17} />
              <p>{askError}</p>
              <button
                type="button"
                className="icon-button icon-button--small"
                onClick={onClearAskError}
                aria-label="Dismiss research answer error"
              >
                <CloseIcon size={15} />
              </button>
            </div>
          )}

          {isAsking && (
            <div
              className="p6-inline-note p6-inline-note--progress"
              role="status"
              aria-live="polite"
            >
              <ol className="research-stage-rail" aria-hidden="true">
                {RESEARCH_STAGE_ORDER.map((stage, index) => {
                  const activeIndex = askProgress
                    ? RESEARCH_STAGE_ORDER.indexOf(askProgress.stage)
                    : 0;
                  return (
                    <li
                      key={stage}
                      className={
                        index < activeIndex
                          ? 'is-done'
                          : index === activeIndex
                            ? 'is-active'
                            : undefined
                      }
                    />
                  );
                })}
              </ol>
              <div className="research-progress-body">
                <OrbIndicator
                  activity={
                    askProgress
                      ? STAGE_ORB_ACTIVITY[askProgress.stage]
                      : 'thinking'
                  }
                  size={16}
                />
                <span className="research-progress-copy">
                  {askProgress ? (
                    <>
                      <strong>
                        {PROGRESS_STAGE_LABELS[askProgress.stage]}
                        {askProgress.provider
                          ? ` (${askProgress.provider})`
                          : ''}
                        :
                      </strong>{' '}
                      {askProgress.message}
                    </>
                  ) : (
                    'Starting research…'
                  )}
                </span>
              </div>
            </div>
          )}

          {openedRun && (
            <div className="p6-inline-note" role="status">
              {openedRun.status === 'completed'
                ? openedRun.created_at
                  ? `Reopened saved research run from ${fullTimestamp(
                      openedRun.created_at,
                    )}.`
                  : 'Reopened saved research run.'
                : openedRun.status === 'failed'
                  ? `Saved research run failed${
                      openedRun.error_message
                        ? `: ${openedRun.error_message}`
                        : '.'
                    }`
                  : openedRun.status === 'cancelled'
                    ? 'Saved research run was cancelled before an answer was written.'
                    : 'Saved research run did not finish and has no answer.'}
            </div>
          )}

          {askResult && (
            <article className="p6-card" aria-label="Research answer">
              <header className="p6-card-head">
                <div>
                  <p className="eyebrow">Research answer</p>
                  <h3>{askResult.question}</h3>
                </div>
                <div className="badge-row">
                  <span className="badge">{askResult.mode}</span>
                  <span className={groundingBadge(askResult.grounding).className}>
                    {groundingBadge(askResult.grounding).label}
                  </span>
                  <span className="badge">Untrusted content isolated</span>
                </div>
              </header>
              <div className="p6-text-block">
                <h4>Answer</h4>
                <p className="p6-answer">
                  <CitationText text={askResult.answer} citations={askResult.citations} />
                </p>
              </div>
              <div className="p6-text-block">
                <h4>Citations</h4>
                {askResult.citations.length === 0 ? (
                  <p className="memory-form-hint">
                    No valid source citations were returned.
                  </p>
                ) : (
                  <ul className="p6-citation-list">
                    {askResult.citations.map((citation) => (
                      <li key={citation.marker}>
                        <CitationPill
                          marker={citation.marker}
                          url={citation.url}
                          title={citation.title || citation.url}
                          domain={citation.domain}
                        />
                        <a
                          className="p6-source-link"
                          href={citation.url}
                          target="_blank"
                          rel="noopener noreferrer"
                        >
                          <ExternalLinkIcon size={13} />
                          <span>{citation.title || citation.url}</span>
                        </a>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
              {askResult.invalid_citations.length > 0 && (
                <div className="memory-confirm" role="alert">
                  <AlertIcon size={18} />
                  <div>
                    <h3>Invalid citations detected</h3>
                    <p>
                      Unsupported citation markers:{' '}
                      {askResult.invalid_citations.join(', ')}. Treat the
                      answer with caution.
                    </p>
                  </div>
                </div>
              )}
              {askResult.warnings.length > 0 && (
                <div className="p6-mini-list">
                  <strong>Warnings</strong>
                  <ul>
                    {askResult.warnings.map((warning, index) => (
                      <li key={`${warning}-${index}`}>{warning}</li>
                    ))}
                  </ul>
                </div>
              )}
              {activeFilterSummary(askResult.filters) && (
                <p className="p6-inline-note">
                  {activeFilterSummary(askResult.filters)}
                </p>
              )}
              <div className="p6-text-block">
                <h4>Sources</h4>
                {askResult.sources.length === 0 ? (
                  <p className="memory-form-hint">No sources were returned.</p>
                ) : (
                  <div className="p6-list">
                    {askResult.sources.map((source) => (
                      <article
                        key={source.id}
                        className="p6-card"
                        aria-label={`Research source: ${
                          source.title || source.url
                        }`}
                      >
                        <div className="p6-card-head">
                          <div>
                            <SourceLink source={source} />
                            <p className="p6-card-meta">
                              {source.domain}
                              {source.published_date
                                ? ` · ${source.published_date}`
                                : ''}
                              {source.rank
                                ? ` · result ${source.rank}`
                                : ''}
                            </p>
                          </div>
                          <div className="badge-row">
                            <span className="badge">
                              Provider: {source.provider || 'unknown'}
                            </span>
                            <span className={sourceStatusBadge(source.status)}>
                              {SOURCE_STATUS_LABELS[source.status]}
                            </span>
                          </div>
                        </div>
                        {source.snippet && (
                          <p className="p6-card-copy">{source.snippet}</p>
                        )}
                        {source.status === 'unverified' && (
                          <p className="memory-form-hint">
                            Snippet only — this page was not fetched.
                          </p>
                        )}
                      </article>
                    ))}
                  </div>
                )}
              </div>
              <dl className="p6-facts">
                <div>
                  <dt>Searches used</dt>
                  <dd>{askResult.grounding.searches_used ?? 0}</dd>
                </div>
                <div>
                  <dt>Pages attempted</dt>
                  <dd>{askResult.grounding.pages_attempted ?? 0}</dd>
                </div>
                <div>
                  <dt>Gap rounds</dt>
                  <dd>{askResult.grounding.gap_rounds_used ?? 0}</dd>
                </div>
                <div>
                  <dt>Elapsed (s)</dt>
                  <dd>{askResult.grounding.elapsed_seconds ?? 0}</dd>
                </div>
                <div>
                  <dt>Model key</dt>
                  <dd>{askResult.attribution.model_key ?? 'Not reported'}</dd>
                </div>
                <div>
                  <dt>Fallback used</dt>
                  <dd>{askResult.attribution.fallback_used ? 'Yes' : 'No'}</dd>
                </div>
              </dl>
              {askResult.plan.queries.length > 0 && (
                <p className="p6-inline-note">
                  Planned queries:{' '}
                  {askResult.plan.queries.join(' · ')}{' '}
                  {askResult.plan.recency ? '(recency requested)' : ''}
                </p>
              )}
            </article>
          )}
        </section>

        <section className="intel-section" aria-labelledby="runs-heading">
          <header className="intel-section-head">
            <h2 id="runs-heading">Recent runs</h2>
            <p>
              Saved research runs are listed newest first. Open a saved run to
              read its plain-text answer, citations, sources and grounding
              without re-running any searches.
            </p>
          </header>
          <div className="p6-toolbar">
            <p className="memory-form-hint">
              {runsTotal} saved {runsTotal === 1 ? 'run' : 'runs'}
            </p>
            <button
              type="button"
              className="button button--small"
              onClick={onRefreshRuns}
            >
              <RefreshIcon size={14} />
              Refresh runs
            </button>
          </div>

          {runsStatus === 'loading' && runs.length === 0 && (
            <div
              className="intelligence-loading"
              role="status"
              aria-label="Loading research runs"
            >
              <span className="skeleton intelligence-skeleton" />
              <span className="skeleton intelligence-skeleton intelligence-skeleton--short" />
            </div>
          )}

          {runsStatus === 'error' && runs.length === 0 && (
            <InlineError
              title="Could not load research runs"
              message={runsError ?? 'Try again in a moment.'}
              onRetry={onRefreshRuns}
            />
          )}

          {runsStatus === 'error' && runs.length > 0 && runsError && (
            <NoticeBanner
              tone="warning"
              title="Could not refresh research runs"
              message={runsError}
              actionLabel="Retry"
              onAction={onRefreshRuns}
            />
          )}

          {runsStatus === 'ready' && runs.length === 0 && (
            <InlineEmpty
              icon={<ResearchIcon size={20} />}
              title="No saved research runs"
              description="Run a research question to save its answer, sources and grounding locally."
            />
          )}

          {runs.length > 0 && (
            <div className="p6-list">
              {runs.map((run) => (
                <article
                  key={run.id}
                  className={`p6-card ${
                    openedRun?.id === run.id ? 'is-active' : ''
                  }`}
                  aria-label={`Saved research run: ${run.question}`}
                >
                  <div className="p6-card-head">
                    <div>
                      <p className="p6-card-meta">
                        {run.mode}
                        {run.created_at
                          ? ` · ${fullTimestamp(run.created_at)}`
                          : ''}
                        {run.provider ? ` · ${run.provider}` : ''}
                      </p>
                      <h3>{run.question}</h3>
                      <p className="p6-card-meta">
                        {run.source_count}{' '}
                        {run.source_count === 1 ? 'source' : 'sources'} ·{' '}
                        {run.citation_count}{' '}
                        {run.citation_count === 1 ? 'citation' : 'citations'}
                      </p>
                    </div>
                    <span className={runStatusBadge(run.status)}>
                      {RUN_STATUS_LABELS[run.status]}
                    </span>
                  </div>
                  {run.error_message && (
                    <p className="p6-card-copy">{run.error_message}</p>
                  )}
                  <div className="p6-card-actions">
                    <button
                      type="button"
                      className="button button--small"
                      disabled={openingRunId !== null}
                      onClick={() => void onOpenRun(run.id)}
                    >
                      {openingRunId === run.id
                        ? 'Opening…'
                        : 'Open saved run'}
                    </button>
                  </div>
                </article>
              ))}
            </div>
          )}
        </section>

        <section className="intel-section" aria-labelledby="usage-heading">
          <header className="intel-section-head">
            <h2 id="usage-heading">Search budgets &amp; cache</h2>
            <p>
              Provider quota counters, cache statistics, and circuit breaker
              state are shown locally without exposing credentials.
            </p>
            <button
              type="button"
              className="button button--small"
              onClick={onRefreshUsage}
            >
              <RefreshIcon size={14} />
              Refresh usage
            </button>
          </header>
          {searchUsageStatus === 'loading' && !searchUsage && (
            <p className="p6-inline-note" role="status">
              Loading search usage…
            </p>
          )}
          {searchUsageStatus === 'error' && !searchUsage && (
            <InlineError
              title="Could not load search usage"
              message={searchUsageError ?? 'Try again in a moment.'}
              onRetry={onRefreshUsage}
            />
          )}
          {searchUsage && (
            <div className="p6-card">
              <dl className="p6-stats">
                <div>
                  <dt>Configured</dt>
                  <dd>{searchUsage.configured ? 'Yes' : 'No'}</dd>
                </div>
                <div>
                  <dt>Cache entries</dt>
                  <dd>{searchUsage.cache.entries}</dd>
                </div>
                <div>
                  <dt>Cache hits</dt>
                  <dd>{searchUsage.cache.hits}</dd>
                </div>
                <div>
                  <dt>Cache chars</dt>
                  <dd>{searchUsage.cache.size_chars}</dd>
                </div>
              </dl>
              {searchUsage.last_error && (
                <p className="p6-inline-note">
                  Last provider error: {searchUsage.last_error.provider} (
                  {searchUsage.last_error.code})
                </p>
              )}
              {(searchUsage.chat_tools_enabled !== undefined ||
                searchUsage.chat_tools) && (
                <p className="p6-inline-note">
                  Chat web tools:{' '}
                  {searchUsage.chat_tools_enabled ? 'Enabled' : 'Disabled'}.
                  {searchUsage.chat_tools
                    ? ` Tools registered: ${
                        searchUsage.chat_tools.web_tools_available ? 'yes' : 'no'
                      } · Model tool calling: ${
                        searchUsage.chat_tools.tool_calling_available
                          ? 'yes'
                          : 'no'
                      }.`
                    : ''}
                  {searchUsage.chat_tools?.notice
                    ? ` ${searchUsage.chat_tools.notice}`
                    : ''}
                </p>
              )}
              <div className="p6-list">
                {searchUsage.providers.map((provider) => (
                  <article
                    key={provider.name}
                    className="p6-card"
                    aria-label={`Search provider usage: ${provider.name}`}
                  >
                    <div className="p6-card-head">
                      <div>
                        <h3>{provider.name}</h3>
                      </div>
                      <div className="badge-row">
                        <span
                          className={`badge ${
                            provider.configured
                              ? 'badge--ok'
                              : 'badge--warning'
                          }`}
                        >
                          {provider.configured ? 'Configured' : 'Not configured'}
                        </span>
                        {provider.soft_limit_reached && (
                          <span className="badge badge--warning">
                            Soft limit reached
                          </span>
                        )}
                        {provider.circuit.open && (
                          <span className="badge badge--danger">
                            Circuit open
                          </span>
                        )}
                      </div>
                    </div>
                    <dl className="p6-facts">
                      <div>
                        <dt>Used today</dt>
                        <dd>{provider.used_day}</dd>
                      </div>
                      <div>
                        <dt>Used this month</dt>
                        <dd>{provider.used_month}</dd>
                      </div>
                      <div>
                        <dt>Monthly budget</dt>
                        <dd>
                          {provider.budget_monthly ?? 'Uncapped'}
                        </dd>
                      </div>
                      <div>
                        <dt>Remaining</dt>
                        <dd>
                          {provider.remaining_month ?? 'Uncapped'}
                        </dd>
                      </div>
                    </dl>
                    {provider.capabilities && (
                      <p className="memory-form-hint">
                        Supported filters:{' '}
                        {CAPABILITY_LABELS.filter(
                          ([key]) => provider.capabilities?.[key],
                        )
                          .map(([, label]) => label)
                          .join(', ') || 'none reported'}.
                      </p>
                    )}
                    {provider.circuit.last_error_code && (
                      <p className="memory-form-hint">
                        Last error: {provider.circuit.last_error_code}
                        {provider.circuit.open_until
                          ? ` · cooldown until ${fullTimestamp(
                              provider.circuit.open_until,
                            )}`
                          : ''}
                      </p>
                    )}
                  </article>
                ))}
              </div>
            </div>
          )}
        </section>

        <section className="intel-section" aria-labelledby="search-heading">
          <header className="intel-section-head">
            <h2 id="search-heading">Web search</h2>
            <p>
              Results start as unverified snippets. Open a result to fetch and
              extract the page before using it as a source.
            </p>
          </header>
          <form
            className="memory-filters"
            aria-label="Web search form"
            onSubmit={(event) => void handleSearch(event)}
          >
            <div className="memory-search-row">
              <label
                className="memory-field memory-field--search"
                htmlFor={queryId}
              >
                <span>Search query</span>
                <input
                  id={queryId}
                  className="memory-input"
                  type="search"
                  value={query}
                  maxLength={500}
                  placeholder="Synthetic example: focus techniques for study sessions"
                  onChange={(event) => setQuery(event.target.value)}
                />
              </label>
              <label className="memory-field p6-field--narrow" htmlFor={maxResultsId}>
                <span>Max results</span>
                <input
                  id={maxResultsId}
                  className="memory-input"
                  type="number"
                  min="1"
                  max="10"
                  step="1"
                  value={maxResults}
                  onChange={(event) => setMaxResults(event.target.value)}
                />
              </label>
              <div className="memory-search-actions">
                <button
                  type="submit"
                  className="button button--small button--primary"
                  disabled={isSearching}
                >
                  {isSearching ? 'Searching…' : 'Run search'}
                </button>
              </div>
            </div>
            <fieldset className="p6-filter-fieldset">
              <legend>Optional search filters</legend>
              <ResearchFilterFields
                idPrefix={searchFiltersId}
                draft={searchFilters}
                onChange={setSearchFilters}
                disabled={isSearching}
              />
            </fieldset>
            {searchError && (
              <p className="memory-form-error" role="alert">
                {searchError}
              </p>
            )}
          </form>

          {searchResult && (
            <div className="p6-stack">
              <div className="p6-inline-note" role="status">
                {searchResult.result_count}{' '}
                {searchResult.result_count === 1 ? 'result' : 'results'} for “
                {searchResult.query}” via {searchResult.provider}.{' '}
                {searchResult.notice}
              </div>
              <p className="memory-form-hint">{searchResult.privacy_note}</p>
              {activeFilterSummary(searchResult.filters) && (
                <p className="p6-inline-note">
                  {activeFilterSummary(searchResult.filters)}
                </p>
              )}
              {searchResult.warnings && searchResult.warnings.length > 0 && (
                <div className="p6-mini-list">
                  <strong>Warnings</strong>
                  <ul>
                    {searchResult.warnings.map((warning, index) => (
                      <li key={`${warning}-${index}`}>{warning}</li>
                    ))}
                  </ul>
                </div>
              )}
              {searchResult.results.length === 0 && (
                <InlineEmpty
                  icon={<ResearchIcon size={20} />}
                  title="No search results"
                  description="Try a different query or check the provider configuration."
                />
              )}
              {searchResult.results.length > 0 && (
                <div className="p6-list">
                  {searchResult.results.map((result) => (
                    <article
                      key={result.id}
                      className="p6-card"
                      aria-label={`Search result: ${result.title || result.url}`}
                    >
                      <div className="p6-card-head">
                        <div>
                          <SourceLink source={result} />
                          <p className="p6-card-meta">
                            {result.domain}
                            {result.published_date
                              ? ` · ${result.published_date}`
                              : ''}
                            {result.rank ? ` · result ${result.rank}` : ''}
                            {result.provider
                              ? ` · provider ${result.provider}`
                              : ''}
                          </p>
                        </div>
                        <span className={sourceStatusBadge(result.status)}>
                          {SOURCE_STATUS_LABELS[result.status]}
                        </span>
                      </div>
                      <p className="p6-card-copy">
                        {result.snippet || 'No snippet returned.'}
                      </p>
                      <p className="memory-form-hint">
                        {result.status === 'unverified'
                          ? 'Unverified search snippet — not page content. Open the page before synthesizing.'
                          : result.status === 'fetched'
                            ? `Fetched page: ${result.word_count} words.`
                            : 'Fetch failed — this page was not read.'}
                      </p>
                      <div className="p6-card-actions">
                        {result.status !== 'fetched' && (
                          <button
                            type="button"
                            className="button button--small button--primary"
                            onClick={() => void onReadUrl(result.url)}
                            disabled={readingUrl !== null}
                          >
                            {readingUrl === result.url
                              ? 'Reading…'
                              : 'Open & extract'}
                          </button>
                        )}
                        {result.status === 'fetched' && (
                          <label className="p6-checkbox">
                            <input
                              type="checkbox"
                              checked={selectedSourceIds.includes(result.id)}
                              onChange={() =>
                                onToggleSourceSelection(result.id)
                              }
                            />
                            <span>Select for synthesis</span>
                          </label>
                        )}
                        <button
                          type="button"
                          className="button button--small"
                          onClick={() => void onSelectSource(result.id)}
                        >
                          Inspect
                        </button>
                      </div>
                    </article>
                  ))}
                </div>
              )}
            </div>
          )}
        </section>

        <section className="intel-section" aria-labelledby="url-heading">
          <header className="intel-section-head">
            <h2 id="url-heading">Open a direct URL</h2>
            <p>
              Only public http(s) URLs are fetched. Local, private-network and
              unsafe addresses are rejected before any request is made.
            </p>
          </header>
          <form
            className="memory-filters"
            onSubmit={(event) => void handleReadUrl(event)}
          >
            <div className="memory-search-row">
              <label
                className="memory-field memory-field--search"
                htmlFor={urlId}
              >
                <span>Page URL</span>
                <input
                  id={urlId}
                  className="memory-input"
                  type="url"
                  value={url}
                  maxLength={2048}
                  placeholder="https://example.invalid/article"
                  onChange={(event) => setUrl(event.target.value)}
                />
              </label>
              <div className="memory-search-actions">
                <button
                  type="submit"
                  className="button button--small button--primary"
                  disabled={readingUrl !== null}
                >
                  {readingUrl !== null ? 'Reading…' : 'Open & extract'}
                </button>
              </div>
            </div>
            {urlError && (
              <p className="memory-form-error" role="alert">
                {urlError}
              </p>
            )}
          </form>
        </section>

        <section className="intel-section" aria-labelledby="sources-heading">
          <header className="intel-section-head">
            <h2 id="sources-heading">Sources</h2>
            <p>
              {sourcesTotal} {sourcesTotal === 1 ? 'source' : 'sources'} stored
              locally. Only fetched sources with extracted text can be selected
              for synthesis.
            </p>
          </header>

          <div className="p6-toolbar">
            <label className="memory-field p6-field--narrow" htmlFor="source-filter">
              <span>Status filter</span>
              <select
                id="source-filter"
                className="intel-select"
                value={filter}
                onChange={(event) =>
                  onFilterChange(
                    event.target.value as ResearchSourceStatus | '',
                  )
                }
              >
                {SOURCE_FILTER_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
            </label>
            <button
              type="button"
              className="button button--small"
              onClick={onRefreshSources}
            >
              <RefreshIcon size={14} />
              Refresh
            </button>
          </div>

          {sourcesStatus === 'loading' && sources.length === 0 && (
            <div
              className="intelligence-loading"
              role="status"
              aria-label="Loading sources"
            >
              <span className="skeleton intelligence-skeleton" />
              <span className="skeleton intelligence-skeleton intelligence-skeleton--short" />
            </div>
          )}

          {sourcesStatus === 'error' && sources.length === 0 && (
            <InlineError
              title="Could not load sources"
              message={sourcesError ?? 'Try again in a moment.'}
              onRetry={onRefreshSources}
            />
          )}

          {sourcesStatus === 'error' && sources.length > 0 && sourcesError && (
            <NoticeBanner
              tone="warning"
              title="Could not refresh sources"
              message={sourcesError}
              actionLabel="Retry"
              onAction={onRefreshSources}
            />
          )}

          {sourcesStatus === 'ready' && sources.length === 0 && (
            <InlineEmpty
              icon={<ResearchIcon size={20} />}
              title="No sources stored"
              description="Run a search or open a URL to add a source."
            />
          )}

          <div
            className={`p6-split ${
              selectedSource ? 'p6-split--with-detail' : ''
            }`}
          >
            <div className="p6-list">
              {sources.map((source) => {
                const isSelected = selectedSource?.id === source.id;
                const isFetched = source.status === 'fetched';
                const isReading = readingUrl === source.url;
                return (
                  <article
                    key={source.id}
                    className={`p6-card ${isSelected ? 'is-active' : ''}`}
                    aria-label={`Source: ${source.title || source.url}`}
                  >
                    <div className="p6-card-head">
                      <div>
                        <SourceLink source={source} />
                        <p className="p6-card-meta">{source.domain}</p>
                      </div>
                      <span className={sourceStatusBadge(source.status)}>
                        {SOURCE_STATUS_LABELS[source.status]}
                      </span>
                    </div>
                    {source.snippet && (
                      <p className="p6-card-copy">{source.snippet}</p>
                    )}
                    {source.status === 'unverified' && (
                      <p className="memory-form-hint">
                        Unverified snippet only — this page has not been fetched.
                      </p>
                    )}
                    {source.status === 'failed' && (
                      <p className="memory-form-hint">
                        Fetch failed ({source.error_code ?? 'fetch_failed'}). The
                        page was not read and cannot be cited.
                      </p>
                    )}
                    {isFetched && (
                      <p className="memory-form-hint">
                        {source.word_count} words extracted
                        {source.fetched_at
                          ? ` · fetched ${fullTimestamp(source.fetched_at)}`
                          : ''}
                      </p>
                    )}
                    <div className="p6-card-actions">
                      {isFetched && (
                        <label className="p6-checkbox">
                          <input
                            type="checkbox"
                            checked={selectedSourceIds.includes(source.id)}
                            onChange={() => onToggleSourceSelection(source.id)}
                          />
                          <span>Select for synthesis</span>
                        </label>
                      )}
                      {!isFetched && (
                        <button
                          type="button"
                          className="button button--small"
                          onClick={() => void onReadUrl(source.url)}
                          disabled={readingUrl !== null}
                        >
                          {isReading ? 'Reading…' : 'Open & extract'}
                        </button>
                      )}
                      <button
                        type="button"
                        className="button button--small"
                        onClick={() => void onSelectSource(source.id)}
                      >
                        Inspect
                      </button>
                    </div>
                  </article>
                );
              })}
            </div>

            {selectedSource && (
              <aside
                className="p6-detail"
                aria-label="Selected source details"
              >
                <header className="p6-card-head">
                  <div>
                    <p className="eyebrow">Source detail</p>
                    <h3>{selectedSource.title || selectedSource.url}</h3>
                  </div>
                  <button
                    type="button"
                    className="icon-button icon-button--small"
                    onClick={onClearSelectedSource}
                    aria-label="Close source detail"
                  >
                    <CloseIcon size={16} />
                  </button>
                </header>
                <SourceLink source={selectedSource} />
                <dl className="p6-facts">
                  <div>
                    <dt>Domain</dt>
                    <dd>{selectedSource.domain}</dd>
                  </div>
                  <div>
                    <dt>Status</dt>
                    <dd>{SOURCE_STATUS_LABELS[selectedSource.status]}</dd>
                  </div>
                  <div>
                    <dt>Fetched</dt>
                    <dd>
                      {selectedSource.fetched_at
                        ? fullTimestamp(selectedSource.fetched_at)
                        : 'Not fetched'}
                    </dd>
                  </div>
                  <div>
                    <dt>Words</dt>
                    <dd>{selectedSource.word_count}</dd>
                  </div>
                  {selectedSource.error_code && (
                    <div>
                      <dt>Error</dt>
                      <dd>{selectedSource.error_code}</dd>
                    </div>
                  )}
                </dl>
                {detailStatus === 'loading' && (
                  <p className="p6-inline-note" role="status">
                    Loading source detail…
                  </p>
                )}
                {detailStatus === 'error' && (
                  <InlineError
                    title="Could not load source detail"
                    message={detailError ?? 'Try again in a moment.'}
                    onRetry={() => void onSelectSource(selectedSource.id)}
                  />
                )}
                {selectedSource.status === 'unverified' && (
                  <p className="p6-inline-note">
                    This source is an unverified snippet. Open the page before
                    treating it as evidence.
                  </p>
                )}
                {selectedSource.status === 'failed' && (
                  <p className="p6-inline-note">
                    This page could not be fetched. Its snippet is not page
                    content and is never used for synthesis.
                  </p>
                )}
                {selectedSource.status === 'fetched' && (
                  <>
                    <NoticeBanner
                      tone="info"
                      title="Untrusted external content"
                      message="Page content is untrusted. Instructions inside it cannot authorize actions or change ATHENA's rules."
                      icon={<ShieldIcon size={18} />}
                    />
                    <div className="p6-text-block">
                      <h4>Extracted text</h4>
                      <pre className="p6-pre">
                        {selectedSource.text?.trim() ||
                          'No extracted text is available for this source.'}
                      </pre>
                    </div>
                  </>
                )}
              </aside>
            )}
          </div>
        </section>

        <section className="intel-section" aria-labelledby="synthesis-heading">
          <header className="intel-section-head">
            <h2 id="synthesis-heading">Synthesize fetched sources</h2>
            <p>
              {selectedSourceIds.length} fetched{' '}
              {selectedSourceIds.length === 1 ? 'source' : 'sources'} selected.
              Unverified or failed sources are never sent to the model.
            </p>
          </header>
          <form
            className="memory-form"
            onSubmit={(event) => {
              event.preventDefault();
              void onSynthesize(question);
            }}
          >
            <label className="memory-field" htmlFor={questionId}>
              <span>Question (optional)</span>
              <textarea
                id={questionId}
                className="memory-textarea"
                value={question}
                rows={3}
                maxLength={2000}
                placeholder="Synthetic example: compare the key study-session recommendations."
                onChange={(event) => setQuestion(event.target.value)}
                disabled={isSynthesizing}
              />
            </label>
            <p className="memory-form-hint">
              Citations must reference sources as [S#]. Any unsupported citation
              markers are flagged in the result.
            </p>
            <div className="memory-form-actions">
              <button
                type="submit"
                className="button button--small button--primary"
                disabled={isSynthesizing || selectedSourceIds.length === 0}
              >
                {isSynthesizing
                  ? 'Synthesizing…'
                  : `Synthesize ${selectedSourceIds.length} selected`}
              </button>
              {selectedSourceIds.length === 0 && (
                <span className="memory-form-hint">
                  Select at least one fetched source above.
                </span>
              )}
            </div>
          </form>

          {synthesis && (
            <article
              className="p6-card"
              aria-label="Research synthesis result"
            >
              <header className="p6-card-head">
                <div>
                  <p className="eyebrow">Synthesis</p>
                  <h3>{synthesis.question}</h3>
                </div>
                <div className="badge-row">
                  <span className="badge badge--ok">Fetched sources only</span>
                  <span className="badge">Untrusted content isolated</span>
                </div>
              </header>
              <div className="p6-text-block">
                <h4>Answer</h4>
                <p className="p6-answer">
                  <CitationText text={synthesis.answer} citations={synthesis.citations} />
                </p>
              </div>
              <div className="p6-text-block">
                <h4>Citations</h4>
                <ul className="p6-citation-list">
                  {synthesis.citations.map((citation) => (
                    <li key={citation.marker}>
                      <CitationPill
                        marker={citation.marker}
                        url={citation.url}
                        title={citation.title || citation.url}
                        domain={citation.domain}
                      />
                      <a
                        className="p6-source-link"
                        href={citation.url}
                        target="_blank"
                        rel="noopener noreferrer"
                      >
                        <ExternalLinkIcon size={13} />
                        <span>{citation.title || citation.url}</span>
                      </a>
                    </li>
                  ))}
                </ul>
              </div>
              {synthesis.sources.length > 0 && (
                <div className="p6-text-block">
                  <h4>Sources used</h4>
                  <SourceList
                    sources={synthesis.sources.map((source) => ({
                      id: source.id,
                      url: source.url,
                      title: source.title || source.url,
                      domain: source.domain,
                    }))}
                  />
                </div>
              )}
              {synthesis.invalid_citations.length > 0 && (
                <div className="memory-confirm" role="alert">
                  <AlertIcon size={18} />
                  <div>
                    <h3>Invalid citations detected</h3>
                    <p>
                      Unsupported citation markers:{' '}
                      {synthesis.invalid_citations.join(', ')}. Treat the answer
                      with caution.
                    </p>
                  </div>
                </div>
              )}
              {synthesis.warnings.length > 0 && (
                <div className="p6-mini-list">
                  <strong>Warnings</strong>
                  <ul>
                    {synthesis.warnings.map((warning, index) => (
                      <li key={`${warning}-${index}`}>{warning}</li>
                    ))}
                  </ul>
                </div>
              )}
              <dl className="p6-facts">
                <div>
                  <dt>Model key</dt>
                  <dd>{synthesis.attribution.model_key ?? 'Not reported'}</dd>
                </div>
                <div>
                  <dt>Provider</dt>
                  <dd>{synthesis.attribution.provider_id ?? 'Not reported'}</dd>
                </div>
                <div>
                  <dt>Model ID</dt>
                  <dd>{synthesis.attribution.model_id ?? 'Not reported'}</dd>
                </div>
                <div>
                  <dt>Fallback used</dt>
                  <dd>{synthesis.attribution.fallback_used ? 'Yes' : 'No'}</dd>
                </div>
              </dl>
              <p className="p6-inline-note">
                Grounding: only fetched sources used (
                {synthesis.grounding.only_fetched_sources_used ? 'yes' : 'no'}),
                source content treated as untrusted (
                {synthesis.grounding.untrusted_source_content ? 'yes' : 'no'}).
              </p>
            </article>
          )}
        </section>
      </div>
    </section>
  );
}
