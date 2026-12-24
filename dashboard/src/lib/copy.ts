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

export const BOOT_COPY = {
  checking: 'Checking your workspace…',
  loadingPage: 'Loading page…',
  title: 'Could not open ATHENA',
  retry: 'Try again',
} as const;

export const LOGIN_COPY = {
  eyebrow: 'Local-first assistant',
  heading: 'A quiet space for your thoughts.',
  lede:
    'Think out loud, shape ideas, and keep the thread. ATHENA runs on your local backend, with conversations stored on your machine and replies streamed from your configured provider.',
  highlightsLabel: 'Workspace highlights',
  points: [
    'Single-user, password-protected workspace',
    'Session cookie stays in this browser',
    'Streaming replies with a Stop control',
  ],
  cardEyebrow: 'Welcome back',
  cardTitle: 'Unlock ATHENA',
  submit: 'Sign in',
  submitting: 'Signing in…',
} as const;

export const LANDING_COPY = {
  demoEyebrow: 'Demo workspace',
  liveEyebrow: 'Private workspace',
  heading: 'A quiet space to think.',
  demoLede:
    'Preview ATHENA with synthetic conversations. Nothing here connects to the backend or a model provider.',
  liveLede:
    'Start a conversation with ATHENA. Messages are saved by your local backend and sent only to the provider it is configured to use.',
} as const;
