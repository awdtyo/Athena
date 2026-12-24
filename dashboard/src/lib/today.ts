export type DueTone = 'overdue' | 'today' | 'soon' | 'later' | 'none';

export interface DueDescription {
  tone: DueTone;
  label: string;
}

function parseIso(iso: string | null | undefined): Date | null {
  if (!iso) {
    return null;
  }
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? null : date;
}

function isSameLocalDay(a: Date, b: Date): boolean {
  return (
    a.getFullYear() === b.getFullYear() &&
    a.getMonth() === b.getMonth() &&
    a.getDate() === b.getDate()
  );
}

export function describeDue(
  iso: string | null | undefined,
  now: Date = new Date(),
  kind: 'task' | 'reminder' = 'task',
): DueDescription {
  const date = parseIso(iso);
  if (!date) {
    return { tone: 'none', label: 'No due date' };
  }
  const time = new Intl.DateTimeFormat(undefined, {
    hour: 'numeric',
    minute: '2-digit',
  }).format(date);
  const day = new Intl.DateTimeFormat(undefined, {
    month: 'short',
    day: 'numeric',
  }).format(date);
  const diff = date.getTime() - now.getTime();
  const sameYear = date.getFullYear() === now.getFullYear();

  if (diff < 0) {
    return {
      tone: 'overdue',
      label: `Overdue · ${day}${sameYear ? '' : ` ${date.getFullYear()}`}, ${time}`,
    };
  }
  if (isSameLocalDay(date, now)) {
    return {
      tone: 'today',
      label: kind === 'reminder' ? `Today · ${time}` : `Due today · ${time}`,
    };
  }
  if (diff < 48 * 60 * 60_000) {
    return { tone: 'soon', label: `Tomorrow · ${time}` };
  }
  return { tone: 'later', label: `${day}, ${time}` };
}

export function gaugeTone(percent: number | null | undefined): 'normal' | 'warn' | 'danger' {
  if (percent === null || percent === undefined || Number.isNaN(percent)) {
    return 'normal';
  }
  if (percent >= 90) {
    return 'danger';
  }
  if (percent >= 75) {
    return 'warn';
  }
  return 'normal';
}

export function clampPercent(value: number | null | undefined): number {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return 0;
  }
  return Math.min(100, Math.max(0, value));
}

export function formatPercent(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return '—';
  }
  return `${Math.round(value)}%`;
}

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined || !Number.isFinite(bytes)) {
    return '—';
  }
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let size = bytes;
  let index = 0;
  while (size >= 1024 && index < units.length - 1) {
    size /= 1024;
    index += 1;
  }
  return `${size >= 10 || index === 0 ? Math.round(size) : size.toFixed(1)} ${units[index]}`;
}
