import { describe, expect, it } from 'vitest';

import { ApiError } from './errors';
import { LiveAthenaApi } from './liveApi';
import { MockAthenaApi } from './mockApi';
import {
  isMessage,
  isToolApprovalActionResponse,
  isToolApprovalListResponse,
  isToolPolicy,
  parseChatStreamEvent,
} from './streamEvents';
import type { ChatStreamEvent, Message, ToolPolicy } from './types';
import {
  NOW_ISO,
  fakeAssistantMessage,
  fakeToolApproval,
  fakeToolPolicy,
  fakeToolSource,
} from '../test/fakes';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function streamResponse(frames: Array<[string, unknown]>): Response {
  const body = frames
    .map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`)
    .join('');
  return new Response(body, {
    status: 200,
    headers: { 'Content-Type': 'text/event-stream' },
  });
}

function createFetch(
  handler: (url: string, init?: RequestInit) => Promise<Response>,
) {
  const calls: Array<{ url: string; init?: RequestInit }> = [];
  const fetchImpl = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input.toString();
    calls.push({ url, init });
    return handler(url, init);
  }) as typeof fetch;
  return { calls, fetchImpl };
}

function streamFrame(event: string, data: unknown) {
  return { event, data: JSON.stringify(data) };
}

describe('chat tool stream event parsing', () => {
  it('parses tool lifecycle, approval, sources and notice events', () => {
    expect(
      parseChatStreamEvent(
        streamFrame('tool_started', {
          conversation_id: 'conv-1',
          assistant_message_id: 'assistant-1',
          tool_call_id: 'call-1',
          tool_name: 'web_search',
          status: 'running',
        }),
      ),
    ).toEqual({
      type: 'tool_started',
      conversation_id: 'conv-1',
      assistant_message_id: 'assistant-1',
      tool_call_id: 'call-1',
      tool_name: 'web_search',
      status: 'running',
    });

    expect(
      parseChatStreamEvent(
        streamFrame('tool_finished', {
          conversation_id: 'conv-1',
          assistant_message_id: 'assistant-1',
          tool_call_id: 'call-1',
          tool_name: 'web_search',
          status: 'completed',
          summary: 'Found synthetic results.',
          error_code: null,
        }),
      ),
    ).toMatchObject({
      type: 'tool_finished',
      tool_name: 'web_search',
      status: 'completed',
      summary: 'Found synthetic results.',
      error_code: undefined,
    });

    expect(
      parseChatStreamEvent(
        streamFrame('approval_required', {
          conversation_id: 'conv-1',
          assistant_message_id: 'assistant-1',
          tool_call_id: 'call-2',
          tool_name: 'create_task',
          approval: fakeToolApproval,
        }),
      ),
    ).toMatchObject({
      type: 'approval_required',
      approval: fakeToolApproval,
    });

    expect(
      parseChatStreamEvent(
        streamFrame('sources', {
          conversation_id: 'conv-1',
          assistant_message_id: 'assistant-1',
          sources: [fakeToolSource],
        }),
      ),
    ).toEqual({
      type: 'sources',
      conversation_id: 'conv-1',
      assistant_message_id: 'assistant-1',
      sources: [fakeToolSource],
    });

    expect(
      parseChatStreamEvent(
        streamFrame('notice', {
          conversation_id: 'conv-1',
          assistant_message_id: 'assistant-1',
          code: 'search_timeout',
          message: 'Search timed out before results arrived.',
        }),
      ),
    ).toMatchObject({
      type: 'notice',
      code: 'search_timeout',
      message: 'Search timed out before results arrived.',
    });
  });

  it('rejects malformed recognized tool events without breaking unknown events', () => {
    expect(
      parseChatStreamEvent(streamFrame('unknown_event', { anything: true })),
    ).toBeNull();
    expect(() =>
      parseChatStreamEvent(
        streamFrame('approval_required', {
          conversation_id: 'conv-1',
          assistant_message_id: 'assistant-1',
          tool_call_id: 'call-2',
          tool_name: 'create_task',
          approval: { id: 'bad' },
        }),
      ),
    ).toThrow(ApiError);
    expect(() =>
      parseChatStreamEvent(
        streamFrame('sources', {
          conversation_id: 'conv-1',
          assistant_message_id: 'assistant-1',
          sources: [{ id: 'missing-url', title: 'Bad' }],
        }),
      ),
    ).toThrow(ApiError);
  });

  it('validates enriched messages, policies and approval response payloads', () => {
    const enriched: Message = {
      ...fakeAssistantMessage,
      tool_calls: [
        {
          id: 'tool-call-1',
          conversation_id: 'conv-1',
          user_message_id: 'user-1',
          assistant_message_id: 'assistant-1',
          tool_call_id: 'call-1',
          round_index: 0,
          tool_name: 'web_search',
          tier: 'approval',
          arguments: { query: 'synthetic' },
          status: 'completed',
          result: { results: [] },
          summary: 'Found synthetic results.',
          error_code: null,
          approval_id: 'approval-1',
          approval: fakeToolApproval,
          sources: [fakeToolSource],
          created_at: NOW_ISO,
          updated_at: NOW_ISO,
        },
      ],
      sources: [fakeToolSource],
    };
    expect(isMessage(enriched)).toBe(true);
    expect(
      isMessage({
        ...fakeAssistantMessage,
        tool_calls: [{ id: 'incomplete' }],
      }),
    ).toBe(false);
    expect(isToolPolicy(fakeToolPolicy)).toBe(true);
    expect(isToolPolicy({ ...fakeToolPolicy, limits: {} })).toBe(false);
    expect(
      isToolApprovalListResponse({
        approvals: [fakeToolApproval],
        total: 1,
      }),
    ).toBe(true);
    expect(
      isToolApprovalActionResponse({ approval: fakeToolApproval }),
    ).toBe(true);
    expect(isToolApprovalActionResponse({ approval: { id: 'bad' } })).toBe(
      false,
    );
  });
});

describe('LiveAthenaApi chat tool endpoints', () => {
  it('sends tools_enabled only when explicitly provided and keeps tool events streaming', async () => {
    const events: ChatStreamEvent[] = [];
    const frames: Array<[string, unknown]> = [
      [
        'start',
        {
          conversation_id: 'conv-1',
          user_message_id: 'user-1',
          assistant_message_id: 'assistant-1',
        },
      ],
      [
        'tool_started',
        {
          conversation_id: 'conv-1',
          assistant_message_id: 'assistant-1',
          tool_call_id: 'call-1',
          tool_name: 'web_search',
        },
      ],
      [
        'tool_finished',
        {
          conversation_id: 'conv-1',
          assistant_message_id: 'assistant-1',
          tool_call_id: 'call-1',
          tool_name: 'web_search',
          status: 'completed',
        },
      ],
      ['delta', { text: 'Here is a synthetic answer.' }],
      [
        'sources',
        {
          conversation_id: 'conv-1',
          assistant_message_id: 'assistant-1',
          sources: [fakeToolSource],
        },
      ],
      [
        'done',
        {
          conversation_id: 'conv-1',
          user_message_id: 'user-1',
          assistant_message: {
            ...fakeAssistantMessage,
            content: 'Here is a synthetic answer.',
            sources: [fakeToolSource],
          },
        },
      ],
    ];
    const { calls, fetchImpl } = createFetch(async () =>
      streamResponse(frames),
    );
    const api = new LiveAthenaApi({ baseUrl: '/athena', fetchImpl });

    await api.streamMessage('conv-1', 'Search for something', {
      toolsEnabled: false,
      onEvent: (event) => events.push(event),
    });

    expect(calls[0]?.url).toBe('/athena/conversations/conv-1/messages');
    expect(calls[0]?.init?.method).toBe('POST');
    expect(JSON.parse(String(calls[0]?.init?.body))).toEqual({
      content: 'Search for something',
      stream: true,
      tools_enabled: false,
    });
    expect(events.map((event) => event.type)).toEqual([
      'start',
      'tool_started',
      'tool_finished',
      'delta',
      'sources',
      'done',
    ]);

    const { calls: omittedCalls, fetchImpl: omittedFetch } = createFetch(
      async () =>
        streamResponse([
          ...frames.slice(0, 1),
          ['delta', { text: 'Plain reply.' }],
          [
            'done',
            {
              conversation_id: 'conv-1',
              user_message_id: 'user-1',
              assistant_message: {
                ...fakeAssistantMessage,
                content: 'Plain reply.',
              },
            },
          ],
        ]),
    );
    const omittedApi = new LiveAthenaApi({
      baseUrl: '/athena',
      fetchImpl: omittedFetch,
    });
    await omittedApi.streamMessage('conv-1', 'Plain request', {
      onEvent: () => undefined,
    });
    expect(JSON.parse(String(omittedCalls[0]?.init?.body))).toEqual({
      content: 'Plain request',
      stream: true,
    });
  });

  it('fetches policy and approval records and posts approval actions', async () => {
    const approvalList = { approvals: [fakeToolApproval], total: 1 };
    const { calls, fetchImpl } = createFetch(async (url, init) => {
      if (url.endsWith('/tools/policy') && init?.method === 'GET') {
        return jsonResponse(fakeToolPolicy);
      }
      if (url.endsWith('/tools/approvals') && init?.method === 'GET') {
        return jsonResponse(approvalList);
      }
      if (url.endsWith('/approvals/approval%2F1/approve')) {
        return jsonResponse({
          approval: {
            ...fakeToolApproval,
            id: 'approval/1',
            status: 'approved',
            decided_at: NOW_ISO,
          },
        });
      }
      if (url.endsWith('/approvals/approval%2F1/reject')) {
        return jsonResponse({
          approval: {
            ...fakeToolApproval,
            id: 'approval/1',
            status: 'rejected',
            decided_at: NOW_ISO,
          },
        });
      }
      if (url.endsWith('/approvals/approval%2F1/execute')) {
        return jsonResponse({
          approval: {
            ...fakeToolApproval,
            id: 'approval/1',
            status: 'executed',
            executed_at: NOW_ISO,
          },
          result: { synthetic: true },
        });
      }
      return jsonResponse({ error: { code: 'not_found', message: 'Missing.' } }, 404);
    });
    const api = new LiveAthenaApi({ baseUrl: '/athena', fetchImpl });

    const policy: ToolPolicy = await api.getToolPolicy();
    expect(policy).toEqual(fakeToolPolicy);
    expect(await api.listToolApprovals()).toEqual(approvalList);
    expect((await api.approveToolApproval('approval/1')).approval.status).toBe(
      'approved',
    );
    expect((await api.rejectToolApproval('approval/1')).approval.status).toBe(
      'rejected',
    );
    const executed = await api.executeToolApproval('approval/1');
    expect(executed.approval.status).toBe('executed');
    expect(executed.result).toEqual({ synthetic: true });

    expect(calls.map((call) => `${call.init?.method} ${call.url}`)).toEqual([
      'GET /athena/tools/policy',
      'GET /athena/tools/approvals',
      'POST /athena/tools/approvals/approval%2F1/approve',
      'POST /athena/tools/approvals/approval%2F1/reject',
      'POST /athena/tools/approvals/approval%2F1/execute',
    ]);
  });

  it('rejects invalid policy and approval payloads', async () => {
    const { fetchImpl } = createFetch(async () =>
      jsonResponse({ version: 1, chat_tools_enabled: 'yes' }),
    );
    const api = new LiveAthenaApi({ baseUrl: '/athena', fetchImpl });
    await expect(api.getToolPolicy()).rejects.toBeInstanceOf(ApiError);
    await expect(api.getToolPolicy()).rejects.toMatchObject({
      status: 502,
      code: 'invalid_response',
    });
  });
});

describe('MockAthenaApi chat tool endpoints', () => {
  it('returns the synthetic default policy and approval actions validate state', async () => {
    const api = new MockAthenaApi({ latencyMs: 0, chunkDelayMs: 0 });
    expect(await api.getToolPolicy()).toEqual(fakeToolPolicy);
    expect(await api.listToolApprovals()).toEqual({ approvals: [], total: 0 });

    await expect(api.approveToolApproval('missing')).rejects.toMatchObject({
      status: 404,
      code: 'tool_approval_not_found',
    });
    await expect(api.executeToolApproval('missing')).rejects.toMatchObject({
      status: 404,
      code: 'tool_approval_not_found',
    });

    const conversation = await api.createConversation();
    const events: ChatStreamEvent[] = [];
    await api.streamMessage(conversation.id, 'Synthetic tools check', {
      toolsEnabled: true,
      onEvent: (event) => events.push(event),
    });
    expect(events[0]?.type).toBe('start');
    expect(events[events.length - 1]?.type).toBe('done');
  });
});
