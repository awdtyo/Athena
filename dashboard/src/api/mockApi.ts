import type {
  AthenaApi,
  Conversation,
  HealthResponse,
  LogoutResponse,
  Message,
  ReadyResponse,
  RequestOptions,
  SessionResponse,
  StreamMessageOptions,
} from './types';
import { ApiError, createAbortError } from './errors';

export interface MockAthenaApiOptions {
  /** Artificial request delay; tests can set 0. */
  latencyMs?: number;
  /** Delay between synthetic streamed words; tests can set 0. */
  chunkDelayMs?: number;
  now?: () => Date;
}

function cloneConversation(conversation: Conversation): Conversation {
  return { ...conversation };
}

function cloneMessage(message: Message): Message {
  return { ...message };
}

function deriveTitle(content: string): string {
  const compact = content.replace(/\s+/g, ' ').trim();
  if (!compact) {
    return 'New conversation';
  }
  if (compact.length <= 60) {
    return compact;
  }
  return `${compact.slice(0, 60).trimEnd()}...`;
}

function abortableDelay(ms: number, signal?: AbortSignal): Promise<void> {
  if (signal?.aborted) {
    return Promise.reject(createAbortError());
  }
  if (ms <= 0) {
    return Promise.resolve();
  }
  return new Promise((resolve, reject) => {
    const onAbort = () => {
      globalThis.clearTimeout(timer);
      reject(createAbortError());
    };
    const timer = globalThis.setTimeout(() => {
      signal?.removeEventListener('abort', onAbort);
      resolve();
    }, ms);
    signal?.addEventListener('abort', onAbort, { once: true });
  });
}

function sortConversations(conversations: Conversation[]): Conversation[] {
  return [...conversations].sort(
    (a, b) => new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime(),
  );
}

function syntheticReply(content: string): string {
  const compact = content.replace(/\s+/g, ' ').trim();
  const excerpt = compact.length > 90 ? `${compact.slice(0, 90).trimEnd()}…` : compact;
  return [
    'This is a synthetic demo response. No live model or backend was contacted.',
    `You wrote: “${excerpt}”`,
    'Use this workspace to preview the chat layout, streamed replies, conversation history, timestamps, error states, and the Stop control. Demo data lives only in this browser tab and resets on reload.',
  ].join('\n\n');
}

/**
 * Isolated, in-memory adapter for UI development and tests.
 * It is only selected when VITE_ATHENA_DEMO_MODE=true and never talks to the
 * backend or an LLM provider. All content is explicitly synthetic.
 */
export class MockAthenaApi implements AthenaApi {
  readonly mode = 'demo' as const;
  private readonly latencyMs: number;
  private readonly chunkDelayMs: number;
  private readonly now: () => Date;
  private readonly conversations = new Map<string, Conversation>();
  private readonly messages = new Map<string, Message[]>();
  private sequence = 0;

  constructor(options: MockAthenaApiOptions = {}) {
    this.latencyMs = options.latencyMs ?? 140;
    this.chunkDelayMs = options.chunkDelayMs ?? 24;
    this.now = options.now ?? (() => new Date());
    this.seedDemoData();
  }

  private seedDemoData(): void {
    const nowMs = this.now().getTime();
    const iso = (offsetMs: number) => new Date(nowMs + offsetMs).toISOString();

    const studyId = 'demo-study-week';
    const studyMessages: Message[] = [
      {
        id: 'demo-message-1',
        conversation_id: studyId,
        role: 'user',
        content: 'What can I explore in demo mode?',
        status: 'complete',
        created_at: iso(-42 * 60_000),
        updated_at: iso(-42 * 60_000),
      },
      {
        id: 'demo-message-2',
        conversation_id: studyId,
        role: 'assistant',
        content:
          'This is a synthetic demo conversation. No live model or backend was contacted.\n\nYou can open this thread, start a new conversation, and send a message to preview streaming replies, timestamps, and the Stop control. Everything here is illustrative and resets when you reload the page.',
        status: 'complete',
        created_at: iso(-41 * 60_000),
        updated_at: iso(-41 * 60_000),
      },
    ];
    const studyConversation: Conversation = {
      id: studyId,
      title: 'Demo: Exploring the workspace',
      created_at: iso(-42 * 60_000),
      updated_at: iso(-41 * 60_000),
    };

    const decisionId = 'demo-decision';
    const decisionMessages: Message[] = [
      {
        id: 'demo-message-3',
        conversation_id: decisionId,
        role: 'user',
        content: 'How could I frame a decision clearly?',
        status: 'complete',
        created_at: iso(-26 * 60 * 60_000),
        updated_at: iso(-26 * 60 * 60_000),
      },
      {
        id: 'demo-message-4',
        conversation_id: decisionId,
        role: 'assistant',
        content:
          'A synthetic example: name the choice in one sentence, list what matters most, note which parts are reversible, and identify the next small step that would reduce uncertainty.',
        status: 'complete',
        created_at: iso(-26 * 60 * 60_000 + 20_000),
        updated_at: iso(-26 * 60 * 60_000 + 20_000),
      },
    ];
    const decisionConversation: Conversation = {
      id: decisionId,
      title: 'Demo: Framing a decision',
      created_at: iso(-26 * 60 * 60_000),
      updated_at: iso(-26 * 60 * 60_000 + 20_000),
    };

    this.conversations.set(studyId, studyConversation);
    this.conversations.set(decisionId, decisionConversation);
    this.messages.set(studyId, studyMessages);
    this.messages.set(decisionId, decisionMessages);
  }

  async getHealth(options: RequestOptions = {}): Promise<HealthResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    return { status: 'ok', service: 'ATHENA', version: 'demo' };
  }

  async getReadiness(options: RequestOptions = {}): Promise<ReadyResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    return {
      status: 'ready',
      checks: {
        database: { ok: true },
        auth: { configured: true, reason: null },
        llm_provider: {
          configured: true,
          provider: 'demo',
          model: 'synthetic-preview',
          reason: null,
        },
      },
    };
  }

  async getSession(options: RequestOptions = {}): Promise<SessionResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    return {
      authenticated: true,
      expires_at: new Date(this.now().getTime() + 7 * 24 * 60 * 60_000).toISOString(),
    };
  }

  async login(password: string, options: RequestOptions = {}): Promise<SessionResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    if (!password.trim()) {
      throw new ApiError({
        status: 401,
        code: 'invalid_credentials',
        message: 'Invalid credentials.',
      });
    }
    return this.getSession(options);
  }

  async logout(options: RequestOptions = {}): Promise<LogoutResponse> {
    await abortableDelay(this.latencyMs, options.signal);
    return { authenticated: false };
  }

  async listConversations(options: RequestOptions = {}): Promise<Conversation[]> {
    await abortableDelay(this.latencyMs, options.signal);
    return sortConversations([...this.conversations.values()]).map(cloneConversation);
  }

  async createConversation(
    title?: string,
    options: RequestOptions = {},
  ): Promise<Conversation> {
    await abortableDelay(this.latencyMs, options.signal);
    this.sequence += 1;
    const timestamp = this.now().toISOString();
    const conversation: Conversation = {
      id: `demo-conversation-${this.sequence}`,
      title: (title ?? '').trim().slice(0, 200) || 'New conversation',
      created_at: timestamp,
      updated_at: timestamp,
    };
    this.conversations.set(conversation.id, conversation);
    this.messages.set(conversation.id, []);
    return cloneConversation(conversation);
  }

  async getMessages(
    conversationId: string,
    options: RequestOptions = {},
  ): Promise<{ conversation: Conversation; messages: Message[] }> {
    await abortableDelay(this.latencyMs, options.signal);
    const conversation = this.conversations.get(conversationId);
    if (!conversation) {
      throw new ApiError({
        status: 404,
        code: 'conversation_not_found',
        message: 'Conversation not found.',
      });
    }
    const messages = this.messages.get(conversationId) ?? [];
    return {
      conversation: cloneConversation(conversation),
      messages: messages.map(cloneMessage),
    };
  }

  async streamMessage(
    conversationId: string,
    content: string,
    options: StreamMessageOptions,
  ): Promise<void> {
    const { signal, onEvent } = options;
    await abortableDelay(this.latencyMs, signal);

    const conversation = this.conversations.get(conversationId);
    if (!conversation) {
      throw new ApiError({
        status: 404,
        code: 'conversation_not_found',
        message: 'Conversation not found.',
      });
    }
    if (!content.trim()) {
      throw new ApiError({
        status: 422,
        code: 'invalid_message',
        message: 'Message must not be empty.',
      });
    }

    const messageList = this.messages.get(conversationId) ?? [];
    this.messages.set(conversationId, messageList);

    this.sequence += 1;
    const timestamp = this.now().toISOString();
    const userMessage: Message = {
      id: `demo-user-${this.sequence}`,
      conversation_id: conversationId,
      role: 'user',
      content,
      status: 'complete',
      created_at: timestamp,
      updated_at: timestamp,
    };
    const assistantMessage: Message = {
      id: `demo-assistant-${this.sequence}`,
      conversation_id: conversationId,
      role: 'assistant',
      content: '',
      status: 'streaming',
      created_at: timestamp,
      updated_at: timestamp,
    };
    messageList.push(userMessage, assistantMessage);

    if (conversation.title === 'New conversation') {
      conversation.title = deriveTitle(content);
    }
    conversation.updated_at = timestamp;

    onEvent({
      type: 'start',
      conversation_id: conversationId,
      user_message_id: userMessage.id,
      assistant_message_id: assistantMessage.id,
    });

    const reply = syntheticReply(content);
    const chunks = reply.match(/\S+\s*/g) ?? [reply];
    let accumulated = '';

    for (const chunk of chunks) {
      try {
        await abortableDelay(this.chunkDelayMs, signal);
      } catch (error) {
        assistantMessage.content = accumulated;
        assistantMessage.status = 'cancelled';
        assistantMessage.updated_at = this.now().toISOString();
        conversation.updated_at = assistantMessage.updated_at;
        throw error;
      }
      accumulated += chunk;
      onEvent({ type: 'delta', text: chunk });
    }

    const finishedAt = this.now().toISOString();
    assistantMessage.content = accumulated;
    assistantMessage.status = 'complete';
    assistantMessage.updated_at = finishedAt;
    conversation.updated_at = finishedAt;

    onEvent({
      type: 'done',
      conversation_id: conversationId,
      user_message_id: userMessage.id,
      assistant_message: cloneMessage(assistantMessage),
    });
  }
}
