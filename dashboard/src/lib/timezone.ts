/**
 * Resolve a valid IANA timezone from the browser, falling back to
 * Asia/Kolkata and then UTC when the runtime cannot provide one.
 */
export function browserTimezone(): string {
  const candidates: string[] = [];
  try {
    const resolved = Intl.DateTimeFormat().resolvedOptions().timeZone;
    if (resolved) {
      candidates.push(resolved);
    }
  } catch {
    // Ignore and use the fallbacks below.
  }
  candidates.push('Asia/Kolkata', 'UTC');
  for (const candidate of candidates) {
    try {
      new Intl.DateTimeFormat('en-US', { timeZone: candidate });
      return candidate;
    } catch {
      // Try the next candidate.
    }
  }
  return 'UTC';
}
