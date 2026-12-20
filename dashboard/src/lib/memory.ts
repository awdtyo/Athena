import type { MemoryCategory, MemorySource } from '../api/types';

export const MEMORY_CATEGORY_LABELS: Readonly<Record<MemoryCategory, string>> = {
  user_fact: 'User fact',
  user_preference: 'User preference',
  project_goal: 'Project or goal',
  episodic_summary: 'Conversation summary',
  active_context: 'Active context',
  procedural_preference: 'Procedural preference',
};

export const MEMORY_SOURCE_LABELS: Readonly<Record<MemorySource, string>> = {
  user_explicit: 'User entry',
  chat_explicit: 'Explicit chat request',
  conversation_summary: 'Conversation summary',
  memory_correction: 'Memory correction',
  assistant_inferred: 'Assistant inferred',
};

export const MEMORY_CATEGORY_OPTIONS: readonly MemoryCategory[] = [
  'user_fact',
  'user_preference',
  'project_goal',
  'episodic_summary',
  'active_context',
  'procedural_preference',
];

export const MEMORY_SOURCE_OPTIONS: readonly MemorySource[] = [
  'user_explicit',
  'chat_explicit',
  'conversation_summary',
  'memory_correction',
  'assistant_inferred',
];

export function memoryCategoryLabel(category: string): string {
  return (
    MEMORY_CATEGORY_LABELS[category as MemoryCategory] ??
    category.replace(/_/g, ' ')
  );
}

export function memorySourceLabel(source: string): string {
  return (
    MEMORY_SOURCE_LABELS[source as MemorySource] ?? source.replace(/_/g, ' ')
  );
}

export function memoryExcerpt(content: string, limit = 72): string {
  const compact = content.replace(/\s+/g, ' ').trim();
  if (compact.length <= limit) {
    return compact;
  }
  return `${compact.slice(0, limit - 1).trimEnd()}…`;
}

export function formatConfidence(confidence: number): string {
  if (!Number.isFinite(confidence)) {
    return 'unknown';
  }
  return `${Math.round(confidence * 100)}%`;
}
