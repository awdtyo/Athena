import { useId, useState } from 'react';
import type { FormEvent } from 'react';
import type {
  ResearchSearchInput,
  ResearchSearchResponse,
  ResearchSource,
  ResearchSourceStatus,
  ResearchStatusResponse,
  ResearchSynthesisResponse,
} from '../api/types';
import type { LoadStatus } from '../hooks/useAthenaApp';
import { fullTimestamp } from '../lib/time';
import { InlineEmpty, InlineError, NoticeBanner } from './Feedback';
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

function sourceStatusBadge(status: ResearchSourceStatus): string {
  if (status === 'fetched') {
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
  const [query, setQuery] = useState('');
  const [maxResults, setMaxResults] = useState('5');
  const [url, setUrl] = useState('');
  const [urlError, setUrlError] = useState<string | null>(null);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [question, setQuestion] = useState('');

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
    await onSearch({ query: cleaned, max_results: parsedMax });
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
                          <p className="p6-card-meta">{result.domain}</p>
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
                <p className="p6-answer">{synthesis.answer}</p>
              </div>
              <div className="p6-text-block">
                <h4>Citations</h4>
                <ul className="p6-citation-list">
                  {synthesis.citations.map((citation) => (
                    <li key={citation.marker}>
                      <span className="badge">{citation.marker}</span>{' '}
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
