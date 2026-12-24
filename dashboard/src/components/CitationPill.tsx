import { Fragment } from 'react';
import type { CitationLike } from '../lib/citations';
import { hostnameFromUrl, safeHttpUrl, stripMarker } from '../lib/citations';

interface CitationPillProps extends CitationLike {
  /** Optional compact label override; defaults to the marker without brackets. */
  shortLabel?: string;
}

export function CitationPill({ marker, url, title, domain, shortLabel }: CitationPillProps) {
  const label = shortLabel ?? stripMarker(marker);
  const displayTitle = title || url;
  const host = domain || hostnameFromUrl(url);

  const tooltip = host ? `${displayTitle} · ${host}` : displayTitle;

  if (!safeHttpUrl(url)) {
    return (
      <span
        className="citation-pill citation-pill--plain"
        title={displayTitle}
        data-citation-tooltip={tooltip}
      >
        {label}
      </span>
    );
  }

  return (
    <a
      className="citation-pill"
      href={url}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={`Source ${label}: ${displayTitle}`}
      data-citation={label}
      data-citation-tooltip={tooltip}
    >
      <span className="citation-pill-label">{label}</span>
    </a>
  );
}

interface CitationTextProps {
  text: string;
  citations: CitationLike[];
  /** When true, unresolved [S#] markers stay visible as plain text (default). */
  className?: string;
}

/**
 * Renders research answer text, replacing resolvable `[S#]` markers with
 * inline citation pills linked to the matching source. Unknown markers are
 * left untouched as text.
 */
export function CitationText({ text, citations, className }: CitationTextProps) {
  const byMarker = new Map<string, CitationLike>();
  for (const citation of citations) {
    byMarker.set(stripMarker(citation.marker), citation);
  }
  const parts = text.split(/(\[S\d+\])/g);
  return (
    <span className={className}>
      {parts.map((part, index) => {
        const match = /^\[(S\d+)\]$/.exec(part);
        if (match) {
          const citation = byMarker.get(match[1]);
          if (citation) {
            return <CitationPill key={`${match[1]}-${index}`} {...citation} />;
          }
        }
        return <Fragment key={index}>{part}</Fragment>;
      })}
    </span>
  );
}
