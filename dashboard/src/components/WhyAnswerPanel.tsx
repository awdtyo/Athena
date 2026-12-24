import { useEffect, useId, useRef } from 'react';
import type { MessageContext } from '../api/types';
import { CloseIcon, InfoIcon } from './Icons';

interface WhyAnswerPanelProps {
  open: boolean;
  loading: boolean;
  error: string | null;
  context: MessageContext | null;
  onClose: () => void;
}

function ValueRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="why-answer-row">
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}

export function WhyAnswerPanel({
  open,
  loading,
  error,
  context,
  onClose,
}: WhyAnswerPanelProps) {
  const titleId = useId();
  const closeRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) {
      return;
    }
    const previous = document.activeElement as HTMLElement | null;
    const timer = window.setTimeout(() => closeRef.current?.focus(), 0);
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener('keydown', handleKeyDown);
      previous?.focus?.();
    };
  }, [open, onClose]);

  if (!open) {
    return null;
  }

  return (
    <div
      className="notification-overlay"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        ref={panelRef}
        className="why-answer-panel"
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        onKeyDown={(event) => {
          if (event.key !== 'Tab') {
            return;
          }
          const focusables = panelRef.current?.querySelectorAll<HTMLElement>(
            'button:not([disabled]), [href], [tabindex]:not([tabindex="-1"])',
          );
          if (!focusables || focusables.length === 0) {
            return;
          }
          const first = focusables[0];
          const last = focusables[focusables.length - 1];
          if (event.shiftKey && document.activeElement === first) {
            event.preventDefault();
            last.focus();
          } else if (!event.shiftKey && document.activeElement === last) {
            event.preventDefault();
            first.focus();
          }
        }}
      >
        <header className="why-answer-head">
          <div className="why-answer-head-copy">
            <InfoIcon size={18} />
            <h2 id={titleId}>Why this answer</h2>
          </div>
          <button
            ref={closeRef}
            type="button"
            className="icon-button icon-button--small"
            onClick={onClose}
            aria-label="Close why this answer"
          >
            <CloseIcon size={17} />
          </button>
        </header>
        <div className="why-answer-body">
          {loading ? (
            <p className="why-answer-state" role="status">
              Loading context…
            </p>
          ) : error ? (
            <p className="why-answer-state" role="alert">
              {error}
            </p>
          ) : !context ? (
            <p className="why-answer-state">
              No context was recorded for this reply.
            </p>
          ) : (
            <>
              <section className="why-answer-section" aria-label="Routing">
                <h3>Routing</h3>
                <dl className="why-answer-list">
                  <ValueRow
                    label="Mode"
                    value={context.route.mode ?? 'Unknown'}
                  />
                  <ValueRow
                    label="Task category"
                    value={context.route.task_category ?? 'Not classified'}
                  />
                  <ValueRow
                    label="Route reason"
                    value={context.route.route_reason ?? 'Not recorded'}
                  />
                  <ValueRow
                    label="Fallback"
                    value={context.route.fallback_used ? 'Used' : 'Not used'}
                  />
                </dl>
              </section>

              <section className="why-answer-section" aria-label="Model">
                <h3>Model</h3>
                <dl className="why-answer-list">
                  <ValueRow
                    label="Provider"
                    value={context.model.provider_id ?? 'Not recorded'}
                  />
                  <ValueRow
                    label="Model"
                    value={context.model.model_id ?? context.model.model_key ?? 'Not recorded'}
                  />
                  {context.model.model_key && (
                    <ValueRow label="Model key" value={context.model.model_key} />
                  )}
                </dl>
              </section>

              <section className="why-answer-section" aria-label="Workspace context">
                <h3>Workspace context</h3>
                <dl className="why-answer-list">
                  <ValueRow
                    label="Space"
                    value={context.space?.name ?? 'Global only'}
                  />
                  <ValueRow
                    label="Style notes"
                    value={
                      context.style_notes.count > 0
                        ? `${context.style_notes.count} active`
                        : 'None'
                    }
                  />
                  <ValueRow
                    label="Memories referenced"
                    value={String(context.memories.length)}
                  />
                </dl>
                {context.style_notes.preview.length > 0 && (
                  <ul className="why-answer-chip-list" aria-label="Style note preview">
                    {context.style_notes.preview.map((note, index) => (
                      <li key={`${index}-${note}`}>{note}</li>
                    ))}
                  </ul>
                )}
                {context.memories.length > 0 && (
                  <ul className="why-answer-chip-list" aria-label="Referenced memories">
                    {context.memories.map((memory) => (
                      <li key={memory.id}>
                        {memory.category}
                        {memory.subject ? `: ${memory.subject}` : ''}
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="why-answer-section" aria-label="Tools used">
                <h3>Tools</h3>
                {context.tools.length === 0 ? (
                  <p className="why-answer-empty">No tools were used for this reply.</p>
                ) : (
                  <ul className="why-answer-tool-list">
                    {context.tools.map((tool, index) => (
                      <li key={`${index}-${tool.tool_name}`}>
                        <span className="why-answer-tool-name">{tool.tool_name}</span>
                        <span className="why-answer-tool-status">{tool.status}</span>
                        <span className="why-answer-tool-summary">{tool.summary}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="why-answer-section" aria-label="Sources">
                <h3>Sources</h3>
                {context.sources.length === 0 ? (
                  <p className="why-answer-empty">No external sources were linked.</p>
                ) : (
                  <ul className="why-answer-source-list">
                    {context.sources.map((source) => (
                      <li key={source.id}>
                        <span className="why-answer-source-title">{source.title}</span>
                        <span className="why-answer-source-url">{source.url}</span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
