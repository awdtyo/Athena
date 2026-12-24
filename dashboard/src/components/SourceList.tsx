import { citationLetter, hostnameFromUrl, safeHttpUrl } from '../lib/citations';

export interface SourceListItem {
  id: string;
  url: string;
  title?: string | null;
  domain?: string | null;
}

interface SourceListProps {
  sources: SourceListItem[];
  label?: string;
  emptyText?: string;
  className?: string;
}

export function SourceList({
  sources,
  label = 'Sources',
  emptyText,
  className,
}: SourceListProps) {
  if (sources.length === 0) {
    return emptyText ? <p className="source-list-empty">{emptyText}</p> : null;
  }
  return (
    <div className={`source-list ${className ?? ''}`.trim()} aria-label={label}>
      <span className="source-list-label">{label}</span>
      <ul className="source-list-items">
        {sources.map((source) => {
          const domain = source.domain || hostnameFromUrl(source.url);
          const letter = citationLetter(domain || source.url);
          const displayTitle = source.title || source.url;
          const safe = safeHttpUrl(source.url);
          return (
            <li className="source-list-item" key={source.id}>
              <span className="source-badge" aria-hidden="true">
                {letter}
              </span>
              <span className="source-list-copy">
                {safe ? (
                  <a
                    className="source-list-link"
                    href={source.url}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {displayTitle}
                  </a>
                ) : (
                  <span className="source-list-link source-list-link--plain">
                    {displayTitle}
                  </span>
                )}
                {domain && <span className="source-list-domain">{domain}</span>}
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
