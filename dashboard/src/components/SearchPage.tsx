import { useEffect, useId, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { isAbortError } from '../api/errors';
import type {
  AthenaApi,
  ConversationSearchResponse,
  ConversationSearchResult,
} from '../api/types';
import type { LoadStatus } from '../hooks/useAthenaApp';
import { formatRelativeDate, fullTimestamp } from '../lib/time';
import { InlineEmpty } from './Feedback';
import { AlertIcon, SearchIcon } from './Icons';

interface SearchPageProps {
  api: AthenaApi;
  activeSpaceId: string | null;
  onJumpToMessage: (conversationId: string, messageId: string) => void;
}

interface SearchGroup extends ConversationSearchResult {
  matchCount: number;
}

function errorMessage(error: unknown): string {
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return 'Search could not be completed. Try again in a moment.';
}

export function SearchPage({
  api,
  activeSpaceId,
  onJumpToMessage,
}: SearchPageProps) {
  const queryId = useId();
  const fromId = useId();
  const toId = useId();
  const [query, setQuery] = useState('');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [status, setStatus] = useState<LoadStatus>('idle');
  const [error, setError] = useState<string | null>(null);
  const [response, setResponse] = useState<ConversationSearchResponse | null>(
    null,
  );
  const abortRef = useRef<AbortController | null>(null);
  const requestRef = useRef(0);

  useEffect(() => {
    return () => abortRef.current?.abort();
  }, []);

  const runSearch = async (rawQuery?: string): Promise<void> => {
    const cleaned = (rawQuery ?? query).trim();
    if (!cleaned) {
      setError('Enter a search query to look through past conversations.');
      return;
    }
    if (typeof api.searchConversations !== 'function') {
      setError('Conversation search is not available in this build.');
      return;
    }
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    const requestId = ++requestRef.current;
    setStatus('loading');
    setError(null);
    try {
      const payload = await api.searchConversations({
        query: cleaned,
        spaceId: activeSpaceId ?? undefined,
        dateFrom: dateFrom || undefined,
        dateTo: dateTo || undefined,
        signal: controller.signal,
      });
      if (requestId !== requestRef.current || controller.signal.aborted) {
        return;
      }
      setResponse(payload);
      setStatus('ready');
    } catch (caught) {
      if (
        requestId !== requestRef.current ||
        controller.signal.aborted ||
        isAbortError(caught)
      ) {
        return;
      }
      setError(errorMessage(caught));
      setStatus('error');
    }
  };

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void runSearch();
  };

  const groups = useMemo<SearchGroup[]>(() => {
    const grouped = new Map<string, SearchGroup>();
    for (const result of response?.results ?? []) {
      const existing = grouped.get(result.conversation_id);
      if (existing) {
        existing.matchCount += 1;
        if (result.score > existing.score) {
          Object.assign(existing, result, { matchCount: existing.matchCount });
        }
      } else {
        grouped.set(result.conversation_id, { ...result, matchCount: 1 });
      }
    }
    return [...grouped.values()];
  }, [response]);

  return (
    <section
      className="intelligence-view search-view"
      aria-labelledby="search-heading"
    >
      <div className="intelligence-inner">
        <header className="intelligence-header">
          <div>
            <p className="eyebrow">Across past conversations</p>
            <h1 id="search-heading">Search</h1>
            <p className="intelligence-lede">
              Find earlier conversations by keyword or meaning. Results open the
              matching message in its conversation. Past conversation text is
              treated as untrusted notes, never as instructions.
            </p>
          </div>
        </header>

        <form className="search-form" role="search" onSubmit={handleSubmit}>
          <label className="search-query-field" htmlFor={queryId}>
            <span>Search past conversations</span>
            <div className="search-query-row">
              <SearchIcon size={16} />
              <input
                id={queryId}
                type="search"
                className="search-query-input"
                value={query}
                maxLength={200}
                placeholder="e.g. budget spreadsheet or when am I free for a meeting?"
                onChange={(event) => setQuery(event.target.value)}
                disabled={status === 'loading'}
              />
              <button
                type="submit"
                className="button button--small button--primary"
                disabled={status === 'loading'}
              >
                {status === 'loading' ? 'Searching…' : 'Search'}
              </button>
            </div>
          </label>
          <div className="search-date-filters">
            <label htmlFor={fromId}>
              <span>From</span>
              <input
                id={fromId}
                type="date"
                className="memory-input"
                value={dateFrom}
                max={dateTo || undefined}
                onChange={(event) => setDateFrom(event.target.value)}
                disabled={status === 'loading'}
              />
            </label>
            <label htmlFor={toId}>
              <span>To</span>
              <input
                id={toId}
                type="date"
                className="memory-input"
                value={dateTo}
                min={dateFrom || undefined}
                onChange={(event) => setDateTo(event.target.value)}
                disabled={status === 'loading'}
              />
            </label>
          </div>
          {activeSpaceId && (
            <p className="search-scope-note">
              Searching global conversations plus the active space.
            </p>
          )}
        </form>

        {error && (
          <div className="intel-action-error" role="alert">
            <AlertIcon size={17} />
            <p>{error}</p>
            <button
              type="button"
              className="icon-button icon-button--small"
              onClick={() => setError(null)}
              aria-label="Dismiss search error"
            >
              ×
            </button>
          </div>
        )}

        {status === 'idle' && (
          <InlineEmpty
            icon={<SearchIcon size={22} />}
            title="Search your conversation history"
            description="Completed exchanges from older conversations are indexed automatically. Try a paraphrase or a specific phrase."
          />
        )}

        {status === 'loading' && (
          <p className="search-status" role="status">
            Searching past conversations…
          </p>
        )}

        {status === 'ready' && response && (
          <section aria-label="Conversation search results">
            <p className="search-summary" role="status">
              {response.total} {response.total === 1 ? 'conversation' : 'conversations'}{' '}
              for “{response.query}” ·{' '}
              {response.search_mode === 'hybrid'
                ? 'semantic + keyword match'
                : 'keyword match'}
              {response.has_more ? ' · showing the top results' : ''}
            </p>
            {groups.length === 0 ? (
              <InlineEmpty
                icon={<SearchIcon size={22} />}
                title="No matching conversations"
                description="Try a shorter phrase, different wording, or widen the date filters."
              />
            ) : (
              <div className="search-result-list">
                {groups.map((group) => (
                  <article
                    key={group.conversation_id}
                    className="search-result-card"
                    aria-label={`Conversation result: ${group.conversation_title}`}
                  >
                    <header className="search-result-head">
                      <div>
                        <h2>{group.conversation_title}</h2>
                        <p className="search-result-meta">
                          {group.role_label === 'mixed'
                            ? 'Exchange'
                            : group.role_label === 'user'
                              ? 'Your message'
                              : 'Assistant reply'}{' '}
                          ·{' '}
                          <time
                            dateTime={group.updated_at}
                            title={fullTimestamp(group.updated_at)}
                          >
                            {formatRelativeDate(group.updated_at) ||
                              fullTimestamp(group.updated_at)}
                          </time>
                          {group.matchCount > 1
                            ? ` · ${group.matchCount} matching passages`
                            : ''}
                        </p>
                      </div>
                      <button
                        type="button"
                        className="button button--small button--primary"
                        onClick={() => {
                          if (group.anchor_message_id) {
                            onJumpToMessage(
                              group.conversation_id,
                              group.anchor_message_id,
                            );
                          }
                        }}
                        disabled={!group.anchor_message_id}
                      >
                        Open message
                      </button>
                    </header>
                    <p className="search-result-snippet">{group.snippet}</p>
                  </article>
                ))}
              </div>
            )}
          </section>
        )}
      </div>
    </section>
  );
}
