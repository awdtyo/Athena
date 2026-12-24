import { describe, expect, it } from 'vitest';
import { applySmartInput, findSmartInputTrigger } from './smartInput';
import { parseClarifyingQuestion } from './questions';
import { buildNextSteps } from './nextSteps';
import { fakeAssistantMessage } from '../test/fakes';
import type { Message } from '../api/types';

const fakeUserMessage: Message = {
  ...fakeAssistantMessage,
  id: 'user-1',
  role: 'user',
  content: 'Question',
};

describe('clarifying question blocks', () => {
  it('parses one strict question and removes the fenced block', () => {
    const content = [
      'Here is the choice.',
      '```athena-questions',
      JSON.stringify({ question: 'Which day works best?', options: ['Today', 'Tomorrow'] }),
      '```',
    ].join('\n');
    const parsed = parseClarifyingQuestion(content);
    expect(parsed.question).toEqual({
      question: 'Which day works best?',
      options: ['Today', 'Tomorrow'],
    });
    expect(parsed.content).toBe('Here is the choice.');
    expect(parsed.content).not.toContain('athena-questions');
  });

  it.each([
    ['one option', { question: 'Pick', options: ['Only one'] }],
    ['five options', { question: 'Pick', options: ['a', 'b', 'c', 'd', 'e'] }],
    ['empty question', { question: '   ', options: ['a', 'b'] }],
    ['duplicate options', { question: 'Pick', options: ['Yes', 'yes'] }],
    ['extra fields', { question: 'Pick', options: ['a', 'b'], action: 'send' }],
    ['non-string option', { question: 'Pick', options: ['a', 2] }],
  ])('leaves invalid block (%s) as plain content', (_label, payload) => {
    const content = 'Before\n```athena-questions\n' + JSON.stringify(payload) + '\n```';
    const parsed = parseClarifyingQuestion(content);
    expect(parsed.question).toBeNull();
    expect(parsed.content).toBe(content);
  });

  it('rejects malformed JSON and multiple blocks', () => {
    expect(parseClarifyingQuestion('```athena-questions\nnot json\n```').question).toBeNull();
    const block = '```athena-questions\n{"question":"Pick?","options":["a","b"]}\n```';
    expect(parseClarifyingQuestion(`${block}\n${block}`).question).toBeNull();
  });
});

describe('smart input triggers', () => {
  it('offers slash commands at the start of the composer', () => {
    const trigger = findSmartInputTrigger('/rem', 4);
    expect(trigger?.mode).toBe('command');
    expect(trigger?.items.map((item) => item.id)).toEqual(['remind']);
  });

  it('maps navigation commands to existing services and templates', () => {
    const slash = findSmartInputTrigger('/memory', 7);
    expect(slash?.items[0]).toMatchObject({ kind: 'navigate', target: 'memory' });
    const applied = applySmartInput('/memory', slash!, slash!.items[0]);
    expect(applied).toEqual({ value: '', caret: 0, navigate: 'memory' });

    const task = findSmartInputTrigger('/task buy milk', 5);
    expect(task?.query).toBe('task');
    const templated = applySmartInput('/task buy milk', task!, task!.items[0]);
    expect(templated.value).toBe('Add a task: buy milk');
    expect(templated.caret).toBe('Add a task:'.length);
  });

  it('does not treat a slash command appended to a sentence as a command', () => {
    const value = 'idk brainstorm more /res';
    expect(findSmartInputTrigger(value, value.length)).toBeNull();
  });

  it('offers @mentions and ignores tokens inside words', () => {
    const mention = findSmartInputTrigger('check @gm', 9);
    expect(mention?.mode).toBe('mention');
    expect(mention?.items.map((item) => item.id)).toEqual(['gmail']);
    expect(findSmartInputTrigger('email@example.com', 11)).toBeNull();
    expect(findSmartInputTrigger('hello world', 11)).toBeNull();
  });

  it('replaces only the active token and keeps surrounding text', () => {
    const trigger = findSmartInputTrigger('Ask @gmail about it', 10);
    expect(trigger).not.toBeNull();
    const applied = applySmartInput('Ask @gmail about it', trigger!, {
      id: 'gmail',
      label: '@gmail',
      hint: '',
      kind: 'mention',
      insert: '@gmail ',
    });
    expect(applied.value).toBe('Ask @gmail about it');
    expect(applied.caret).toBe(10);
  });
});

describe('next steps', () => {
  it('returns at most three deterministic chips for the latest assistant reply', () => {
    const messages: Message[] = [
      fakeUserMessage,
      {
        ...fakeAssistantMessage,
        id: 'assistant-steps',
        content:
          'First write the plan.\n```ts\nconst x = 1;\n```\nAccording to one source, then review the steps and due deadline.',
        status: 'complete',
      },
    ];
    const steps = buildNextSteps(messages);
    expect(steps.length).toBeLessThanOrEqual(3);
    expect(steps.map((step) => step.id)).toEqual([
      'explain-code',
      'go-deeper',
      'make-checklist',
    ]);
    expect(buildNextSteps(messages)).toEqual(steps);
  });

  it('returns nothing while streaming or without a completed reply', () => {
    expect(
      buildNextSteps([fakeUserMessage, { ...fakeAssistantMessage, status: 'streaming' }]),
    ).toEqual([]);
    expect(buildNextSteps([fakeUserMessage])).toEqual([]);
  });
});
