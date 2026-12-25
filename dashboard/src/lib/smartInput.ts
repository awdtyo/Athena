export type SmartInputTarget = 'memory' | 'files' | 'google';

export interface SmartInputSuggestion {
  id: string;
  label: string;
  hint: string;
  kind: 'template' | 'mention' | 'navigate';
  insert?: string;
  target?: SmartInputTarget;
}

export interface SmartInputTrigger {
  mode: 'command' | 'mention';
  query: string;
  start: number;
  end: number;
  key: string;
  items: SmartInputSuggestion[];
}

const SLASH_COMMANDS: SmartInputSuggestion[] = [
  {
    id: 'task',
    label: '/task',
    hint: 'Draft a task — you review it before anything is saved.',
    kind: 'template',
    insert: 'Add a task: ',
  },
  {
    id: 'remind',
    label: '/remind',
    hint: 'Draft a reminder — you review it before anything is saved.',
    kind: 'template',
    insert: 'Remind me to ',
  },
  {
    id: 'research',
    label: '/research',
    hint: 'Start a research question.',
    kind: 'template',
    insert: 'Research: ',
  },
  {
    id: 'background',
    label: '/background',
    hint: 'Run a task in the background — results appear in this chat.',
    kind: 'template',
    insert: '/background ',
  },
  { id: 'memory', label: '/memory', hint: 'Open Memory.', kind: 'navigate', target: 'memory' },
  { id: 'files', label: '/files', hint: 'Open Files.', kind: 'navigate', target: 'files' },
  { id: 'drive', label: '/drive', hint: 'Open Google Drive.', kind: 'navigate', target: 'google' },
  {
    id: 'calendar',
    label: '/calendar',
    hint: 'Open Google Calendar.',
    kind: 'navigate',
    target: 'google',
  },
  { id: 'mail', label: '/mail', hint: 'Open Gmail.', kind: 'navigate', target: 'google' },
];

const MENTIONS: SmartInputSuggestion[] = [
  {
    id: 'gmail',
    label: '@gmail',
    hint: 'Reference Gmail in your message.',
    kind: 'mention',
    insert: '@gmail ',
  },
  {
    id: 'drive',
    label: '@drive',
    hint: 'Reference Google Drive in your message.',
    kind: 'mention',
    insert: '@drive ',
  },
  {
    id: 'calendar',
    label: '@calendar',
    hint: 'Reference Google Calendar in your message.',
    kind: 'mention',
    insert: '@calendar ',
  },
  {
    id: 'tasks',
    label: '@tasks',
    hint: 'Reference tasks and reminders in your message.',
    kind: 'mention',
    insert: '@tasks ',
  },
  {
    id: 'memory',
    label: '@memory',
    hint: 'Reference saved memory in your message.',
    kind: 'mention',
    insert: '@memory ',
  },
  {
    id: 'files',
    label: '@files',
    hint: 'Reference processed files in your message.',
    kind: 'mention',
    insert: '@files ',
  },
  {
    id: 'research',
    label: '@research',
    hint: 'Reference research sources in your message.',
    kind: 'mention',
    insert: '@research ',
  },
];

function isWhitespace(char: string): boolean {
  return /\s/.test(char);
}

/** Locate an active slash-command or @mention token at the caret. */
export function findSmartInputTrigger(
  value: string,
  caret: number,
  documentMentions: SmartInputSuggestion[] = [],
): SmartInputTrigger | null {
  if (caret < 1 || caret > value.length) {
    return null;
  }
  let start = caret - 1;
  while (start > 0 && !isWhitespace(value[start]) && value[start] !== '/' && value[start] !== '@') {
    start -= 1;
  }
  const marker = value[start];
  if (marker !== '/' && marker !== '@') {
    return null;
  }
  if (start > 0 && !isWhitespace(value[start - 1])) {
    return null;
  }
  if (marker === '/' && value.slice(0, start).trim().length > 0) {
    return null;
  }
  let end = caret;
  while (end < value.length && !isWhitespace(value[end])) {
    end += 1;
  }
  const query = value.slice(start + 1, caret);
  if (query.includes(marker)) {
    return null;
  }
  const source =
    marker === '/'
      ? SLASH_COMMANDS
      : [...documentMentions, ...MENTIONS];
  const needle = query.toLowerCase();
  const items = source.filter((item) =>
    item.label.slice(1).toLowerCase().startsWith(needle),
  );
  if (items.length === 0) {
    return null;
  }
  return {
    mode: marker === '/' ? 'command' : 'mention',
    query,
    start,
    end,
    key: `${marker}:${start}:${query}`,
    items,
  };
}

export interface MentionDocument {
  id: string;
  display_name: string;
  /** Upload lifecycle status; omitted legacy mentions are treated as ready. */
  status?: string;
}

export interface AppliedSmartInput {
  value: string;
  caret: number;
  navigate?: SmartInputTarget;
}

/** Replace the active token with the chosen suggestion. */
export function applySmartInput(
  value: string,
  trigger: SmartInputTrigger,
  suggestion: SmartInputSuggestion,
): AppliedSmartInput {
  const before = value.slice(0, trigger.start);
  const after = value.slice(trigger.end);
  if (suggestion.kind === 'navigate') {
    const trimmedAfter = after.startsWith(' ') ? after.slice(1) : after;
    return {
      value: `${before}${trimmedAfter}`,
      caret: before.length,
      navigate: suggestion.target,
    };
  }
  let insert = suggestion.insert ?? suggestion.label;
  if (after.startsWith(' ') && insert.endsWith(' ')) {
    insert = insert.slice(0, -1);
  }
  const next = `${before}${insert}${after}`;
  return { value: next, caret: before.length + insert.length };
}
