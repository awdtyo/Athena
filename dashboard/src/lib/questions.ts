export interface ClarifyingQuestion {
  question: string;
  options: string[];
}

export interface ParsedClarifyingQuestion {
  question: ClarifyingQuestion | null;
  content: string;
}

export const MAX_QUESTION_LENGTH = 240;
export const MAX_OPTION_LENGTH = 120;
export const MIN_QUESTION_OPTIONS = 2;
export const MAX_QUESTION_OPTIONS = 4;

const FENCE_RE = /```athena-questions[ \t]*\r?\n([\s\S]*?)```/g;

function validateQuestion(raw: string): ClarifyingQuestion | null {
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return null;
  }
  if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
    return null;
  }
  const record = parsed as Record<string, unknown>;
  const keys = Object.keys(record);
  if (keys.length !== 2 || !keys.includes('question') || !keys.includes('options')) {
    return null;
  }
  if (typeof record.question !== 'string') {
    return null;
  }
  const question = record.question.trim();
  if (question.length === 0 || question.length > MAX_QUESTION_LENGTH) {
    return null;
  }
  if (!Array.isArray(record.options)) {
    return null;
  }
  if (
    record.options.length < MIN_QUESTION_OPTIONS ||
    record.options.length > MAX_QUESTION_OPTIONS
  ) {
    return null;
  }
  const options: string[] = [];
  const seen = new Set<string>();
  for (const option of record.options) {
    if (typeof option !== 'string') {
      return null;
    }
    const cleaned = option.trim();
    if (
      cleaned.length === 0 ||
      cleaned.length > MAX_OPTION_LENGTH ||
      seen.has(cleaned.toLowerCase())
    ) {
      return null;
    }
    seen.add(cleaned.toLowerCase());
    options.push(cleaned);
  }
  return { question, options };
}

/**
 * Strictly validate a fenced athena-questions block. Invalid blocks are left
 * untouched so they render as plain text; a valid block is removed from the
 * rendered answer and surfaced as option buttons.
 */
export function parseClarifyingQuestion(content: string): ParsedClarifyingQuestion {
  const matches = Array.from(content.matchAll(FENCE_RE));
  if (matches.length === 0) {
    return { question: null, content };
  }
  if (matches.length > 1) {
    return { question: null, content };
  }
  const match = matches[0];
  const question = validateQuestion(match[1].trim());
  if (!question) {
    return { question: null, content };
  }
  const start = match.index ?? 0;
  const cleaned = `${content.slice(0, start)}${content.slice(start + match[0].length)}`
    .replace(/\n{3,}/g, '\n\n')
    .trim();
  return { question, content: cleaned };
}
