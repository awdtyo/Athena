export interface SharedTarget {
  title: string;
  text: string;
  url: string;
  prefill: string;
}

function cleanValue(value: string | null, maxLength: number): string {
  return (value ?? '').split('\u0000').join('').trim().slice(0, maxLength);
}

/**
 * Read a PWA share-target payload from the query string and immediately strip
 * the shared parameters from the visible URL. Nothing is persisted locally.
 */
export function consumeShareTarget(
  location: Pick<Location, 'pathname' | 'search' | 'hash'> = window.location,
  history: Pick<History, 'replaceState'> = window.history,
): SharedTarget | null {
  const params = new URLSearchParams(location.search);
  const title = cleanValue(params.get('title'), 200);
  const text = cleanValue(params.get('text'), 4000);
  const url = cleanValue(params.get('url'), 2048);
  if (!title && !text && !url) {
    return null;
  }
  const parts = [title, text, url].filter(Boolean);
  const prefill = parts.join('\n\n').slice(0, 8000);
  params.delete('title');
  params.delete('text');
  params.delete('url');
  const query = params.toString();
  const nextUrl = `${location.pathname}${query ? `?${query}` : ''}${location.hash}`;
  try {
    history.replaceState({}, '', nextUrl);
  } catch {
    // URL rewriting may be blocked in hardened browser contexts.
  }
  return { title, text, url, prefill };
}
