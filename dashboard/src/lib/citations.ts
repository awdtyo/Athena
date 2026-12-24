export interface CitationLike {
  marker: string;
  url: string;
  title: string;
  domain?: string;
}

export function safeHttpUrl(url: string): boolean {
  return /^https?:\/\//i.test(url);
}

export function hostnameFromUrl(url: string): string {
  try {
    return new URL(url).hostname.replace(/^www\./i, '');
  } catch {
    return '';
  }
}

export function citationLetter(domainOrUrl?: string | null): string {
  const raw = (domainOrUrl ?? '').trim();
  const match = raw.match(/[a-z0-9]/i);
  return match ? match[0].toUpperCase() : 'S';
}

export function stripMarker(marker: string): string {
  return marker.replace(/^\[|\]$/g, '').trim() || 'S';
}
