import { describe, expect, it } from 'vitest';
import { SseParser } from './sse';

describe('SseParser', () => {
  it('parses frames split across arbitrary chunk boundaries', () => {
    const parser = new SseParser();
    const messages = [
      ...parser.push('event: start\ndata: {"a":'),
      ...parser.push('1}\n\nevent: delta\ndata: {"text":"hi"}\n\n'),
    ];

    expect(messages).toEqual([
      { event: 'start', data: '{"a":1}' },
      { event: 'delta', data: '{"text":"hi"}' },
    ]);
  });

  it('supports CRLF line endings and multi-line data', () => {
    const parser = new SseParser();
    const messages = parser.push(
      'event: delta\r\ndata: first line\r\ndata: second line\r\n\r\n',
    );

    expect(messages).toEqual([
      { event: 'delta', data: 'first line\nsecond line' },
    ]);
  });

  it('ignores comments and captures event ids', () => {
    const parser = new SseParser();

    expect(parser.push(': keepalive\n\n')).toEqual([]);
    expect(parser.push('id: 42\nevent: done\ndata: {}\n\n')).toEqual([
      { event: 'done', data: '{}', id: '42' },
    ]);
  });

  it('uses message as the default event name and accepts data without a space', () => {
    const parser = new SseParser();

    expect(parser.push('data:{"ok":true}\n\n')).toEqual([
      { event: 'message', data: '{"ok":true}' },
    ]);
  });

  it('dispatches a final unterminated frame on finish', () => {
    const parser = new SseParser();
    expect(parser.push('event: done\ndata: final')).toEqual([]);
    expect(parser.finish()).toEqual([{ event: 'done', data: 'final' }]);
    expect(parser.finish()).toEqual([]);
  });

  it('resets the event name between frames and ignores frames with no data', () => {
    const parser = new SseParser();
    expect(parser.push('event: start\n\n')).toEqual([]);
    expect(parser.push('data: payload\n\n')).toEqual([
      { event: 'message', data: 'payload' },
    ]);
  });
});
