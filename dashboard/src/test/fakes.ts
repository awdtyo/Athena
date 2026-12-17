import { vi } from 'vitest';
import type {
  AthenaApi,
  Conversation,
  DashboardMode,
  HealthResponse,
  LogoutResponse,
  Message,
  ReadyResponse,
  RequestOptions,
  SessionResponse,
  StreamMessageOptions,
} from '../api/types';

export const NOW_ISO = '2026-12-17T10:00:00.000Z';
export const EXPIRES_ISO = '2026-12-24T10:00:00.000Z';

export const fakeConversation: Conversation = {
  id: 'conv-1',
  title: 'Synthetic test conversation',
  created_at: NOW_ISO,
  updated_at: NOW_ISO,
};

export const fakeAssistantMessage: Message = {
  id: 'assistant-1',
  conversation_id: 'conv-1',
  role: 'assistant',
  content: 'Recovered reply',
  status: 'complete',
  created_at: NOW_ISO,
  updated_at: NOW_ISO,
};

export function makeReadiness(
  overrides: {
    configured?: boolean;
    provider?: string;
    model?: string;
    reason?: string | null;
  } = {},
): ReadyResponse {
  const configured = overrides.configured ?? true;
  return {
    status: configured ? 'ready' : 'not_ready',
    checks: {
      database: { ok: true },
      auth: { configured: true, reason: null },
      llm_provider: {
        configured,
        provider: overrides.provider ?? 'groq',
        model: overrides.model ?? 'test-model',
        reason:
          overrides.reason === undefined
            ? configured
              ? null
              : 'provider_not_configured'
            : overrides.reason,
      },
    },
  };
}

export class FakeAthenaApi implements AthenaApi {
  readonly mode: DashboardMode;

  getHealth = vi.fn(
    async (_options?: RequestOptions): Promise<HealthResponse> => ({
      status: 'ok',
      service: 'ATHENA',
      version: '0.1.0',
    }),
  );

  getReadiness = vi.fn(
    async (_options?: RequestOptions): Promise<ReadyResponse> => makeReadiness(),
  );

  getSession = vi.fn(
    async (_options?: RequestOptions): Promise<SessionResponse> => ({
      authenticated: true,
      expires_at: EXPIRES_ISO,
    }),
  );

  login = vi.fn(
    async (_password: string, _options?: RequestOptions): Promise<SessionResponse> => ({
      authenticated: true,
      expires_at: EXPIRES_ISO,
    }),
  );

  logout = vi.fn(
    async (_options?: RequestOptions): Promise<LogoutResponse> => ({
      authenticated: false,
    }),
  );

  listConversations = vi.fn(
    async (_options?: RequestOptions): Promise<Conversation[]> => [],
  );

  createConversation = vi.fn(
    async (_title?: string, _options?: RequestOptions): Promise<Conversation> => ({
      ...fakeConversation,
    }),
  );

  getMessages = vi.fn(
    async (
      _conversationId: string,
      _options?: RequestOptions,
    ): Promise<{ conversation: Conversation; messages: Message[] }> => ({
      conversation: { ...fakeConversation },
      messages: [],
    }),
  );

  streamMessage = vi.fn(
    async (
      _conversationId: string,
      _content: string,
      _options: StreamMessageOptions,
    ): Promise<void> => undefined,
  );

  constructor(mode: DashboardMode = 'live') {
    this.mode = mode;
  }
}
