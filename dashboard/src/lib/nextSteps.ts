import type { Message } from '../api/types';

export interface NextStep {
  id: string;
  label: string;
  prompt: string;
}

interface NextStepRule {
  id: string;
  test: (assistant: Message, context: string) => boolean;
  label: string;
  prompt: string;
}

const RULES: NextStepRule[] = [
  {
    id: 'explain-code',
    test: (_assistant, content) => /```|function |\bconst \b|\bclass \b|\bdef \b/i.test(content),
    label: 'Explain the code',
    prompt: 'Explain the code in your reply, step by step.',
  },
  {
    id: 'go-deeper',
    test: (assistant, content) =>
      assistant.task_category === 'research_analysis' ||
      /\b(source|sources|study|studies|research|citation|according to)\b/i.test(content),
    label: 'Go deeper',
    prompt: 'Go deeper and compare the strongest evidence with sources.',
  },
  {
    id: 'make-checklist',
    test: (_assistant, content) =>
      /\b(step|steps|plan|first|then|next)\b/i.test(content),
    label: 'Make a checklist',
    prompt: 'Turn that into a short checklist of concrete next steps.',
  },
  {
    id: 'shorter',
    test: (_assistant, content) => content.length > 240,
    label: 'Make it shorter',
    prompt: 'Make that shorter and more direct.',
  },
  {
    id: 'add-task',
    test: (_assistant, content) => /\b(task|todo|to-do|remind|deadline|due)\b/i.test(content),
    label: 'Draft a task',
    prompt: 'Add a task: ',
  },
];

const FALLBACKS: NextStep[] = [
  {
    id: 'shorter',
    label: 'Make it shorter',
    prompt: 'Make that shorter and more direct.',
  },
  {
    id: 'next-step',
    label: 'What next?',
    prompt: 'What should I do next?',
  },
];

/**
 * Deterministic, local next-step chips (max 3) derived from the latest
 * assistant reply. Chips only prefill the composer; they never send or write.
 */
export function buildNextSteps(messages: Message[]): NextStep[] {
  const lastAssistant = [...messages]
    .reverse()
    .find((message) => message.role === 'assistant');
  if (!lastAssistant || lastAssistant.status !== 'complete') {
    return [];
  }
  const content = lastAssistant.content ?? '';
  const steps: NextStep[] = [];
  const seen = new Set<string>();
  for (const rule of RULES) {
    if (steps.length >= 3) {
      break;
    }
    if (seen.has(rule.id)) {
      continue;
    }
    if (rule.test(lastAssistant, content)) {
      seen.add(rule.id);
      steps.push({ id: rule.id, label: rule.label, prompt: rule.prompt });
    }
  }
  for (const fallback of FALLBACKS) {
    if (steps.length >= 2) {
      break;
    }
    if (!seen.has(fallback.id)) {
      seen.add(fallback.id);
      steps.push(fallback);
    }
  }
  return steps.slice(0, 3);
}
