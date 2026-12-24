export function greetingForDate(date: Date = new Date()): string {
  const hour = date.getHours();
  if (hour < 12) {
    return 'Good morning, sir.';
  }
  if (hour < 17) {
    return 'Good afternoon, sir.';
  }
  return 'Good evening, sir.';
}

export function todayDateLabel(date: Date = new Date()): string {
  return new Intl.DateTimeFormat(undefined, {
    weekday: 'long',
    day: 'numeric',
    month: 'long',
  }).format(date);
}

export const TODAY_COPY = {
  greetingSubline:
    'The house is in order. Here is what deserves your attention today.',
  briefingEmpty: 'No briefing has been prepared yet, sir.',
  tasksEmpty: 'Nothing is due, sir. A rare and welcome quiet.',
  remindersEmpty: 'No reminders are waiting, sir.',
  googleDisabled: 'Google services are not enabled on this backend, sir.',
  googleDisconnected: 'Google is not connected, sir.',
  searchEmpty: 'No search provider is configured, sir.',
} as const;
