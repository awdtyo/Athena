export type DashboardMode = 'live' | 'demo';

export type MessageRole = 'system' | 'user' | 'assistant';

export type MessageStatus = 'streaming' | 'complete' | 'cancelled' | 'error';

export interface Conversation {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface Message {
  id: string;
  conversation_id: string;
  role: MessageRole;
  content: string;
  status: MessageStatus;
  created_at: string;
  updated_at: string;
  /** Client-only safe error/status detail shown alongside an error message. */
  notice?: string;
}

export interface HealthResponse {
  status: string;
  service: string;
  version: string;
}

export interface ReadyResponse {
  status: 'ready' | 'not_ready' | string;
  checks: {
    database: { ok: boolean };
    auth: { configured: boolean; reason: string | null };
    llm_provider: {
      configured: boolean;
      provider: string;
      model: string;
      reason: string | null;
    };
  };
}

export interface SessionResponse {
  authenticated: true;
  expires_at: string;
}

export interface LogoutResponse {
  authenticated: false;
}

export interface MessageStreamStartEvent {
  type: 'start';
  conversation_id: string;
  user_message_id: string;
  assistant_message_id: string;
}

export interface MessageStreamDeltaEvent {
  type: 'delta';
  text: string;
}

export interface MessageStreamDoneEvent {
  type: 'done';
  conversation_id: string;
  user_message_id: string;
  assistant_message: Message;
}

export interface MessageStreamErrorEvent {
  type: 'error';
  code: string;
  message: string;
  conversation_id: string;
  assistant_message_id: string;
  assistant_message: Message;
}

export type ChatStreamEvent =
  | MessageStreamStartEvent
  | MessageStreamDeltaEvent
  | MessageStreamDoneEvent
  | MessageStreamErrorEvent;

export interface RequestOptions {
  signal?: AbortSignal;
}

export interface StreamMessageOptions extends RequestOptions {
  onEvent: (event: ChatStreamEvent) => void;
}

export interface AthenaApi {
  readonly mode: DashboardMode;
  getHealth(options?: RequestOptions): Promise<HealthResponse>;
  getReadiness(options?: RequestOptions): Promise<ReadyResponse>;
  getSession(options?: RequestOptions): Promise<SessionResponse>;
  login(password: string, options?: RequestOptions): Promise<SessionResponse>;
  logout(options?: RequestOptions): Promise<LogoutResponse>;
  listConversations(options?: RequestOptions): Promise<Conversation[]>;
  createConversation(title?: string, options?: RequestOptions): Promise<Conversation>;
  getMessages(
    conversationId: string,
    options?: RequestOptions,
  ): Promise<{ conversation: Conversation; messages: Message[] }>;
  streamMessage(
    conversationId: string,
    content: string,
    options: StreamMessageOptions,
  ): Promise<void>;
}
