import { useEffect, useRef } from 'react';
import type { DashboardMode, Conversation, ReadyResponse, Space } from '../api/types';
import type {
  ConnectionStatus,
  DashboardView,
  LoadStatus,
} from '../hooks/useAthenaApp';
import { formatRelativeDate, fullTimestamp } from '../lib/time';
import { Brand } from './Brand';
import { InlineEmpty, InlineError } from './Feedback';
import {
  CloseIcon,
  ConversationIcon,
  FilesIcon,
  GoogleIcon,
  HomeIcon,
  LogOutIcon,
  MemoryIcon,
  PlusIcon,
  SearchIcon,
  ResearchIcon,
  SettingsIcon,
  ShieldIcon,
  SparkIcon,
  SystemIcon,
  TaskIcon,
} from './Icons';

interface SidebarProps {
  open: boolean;
  mode: DashboardMode;
  connectionStatus: ConnectionStatus;
  readiness: ReadyResponse | null;
  conversations: Conversation[];
  status: LoadStatus;
  error: string | null;
  activeView: DashboardView;
  activeConversationId: string | null;
  spaces: Space[];
  activeSpaceId: string | null;
  isLoggingOut: boolean;
  logoutError: string | null;
  onSelect: (conversationId: string) => void;
  onNew: () => void;
  onShowToday: () => void;
  onShowChat: () => void;
  onShowSearch: () => void;
  onShowTasks: () => void;
  onShowResearch: () => void;
  onShowFiles: () => void;
  onShowGoogle: () => void;
  onShowWorkspace: () => void;
  onSelectSpace: (spaceId: string | null) => void;
  onShowIntelligence: () => void;
  onShowMemory: () => void;
  onShowSystem: () => void;
  onShowPermissions: () => void;
  onShowSettings: () => void;
  onRetry: () => void;
  onClose: () => void;
  onLogout: () => void;
  onOpenPalette: () => void;
}

function ConversationSkeleton() {
  return (
    <div className="conversation-skeleton" role="status" aria-label="Loading conversations">
      {[0, 1, 2, 3].map((index) => (
        <div className="skeleton-row" key={index} aria-hidden="true">
          <span className="skeleton skeleton-icon" />
          <span className="skeleton-lines">
            <span className="skeleton skeleton-line skeleton-line--wide" />
            <span className="skeleton skeleton-line skeleton-line--short" />
          </span>
        </div>
      ))}
    </div>
  );
}

function sidebarStatus(
  mode: DashboardMode,
  connectionStatus: ConnectionStatus,
  readiness: ReadyResponse | null,
): { title: string; detail: string; tone: string } {
  if (mode === 'demo') {
    return {
      title: 'Demo workspace',
      detail: 'Synthetic data only',
      tone: 'demo',
    };
  }
  if (connectionStatus === 'offline') {
    return {
      title: 'Backend offline',
      detail: 'Connection unavailable',
      tone: 'offline',
    };
  }
  if (connectionStatus === 'checking') {
    return {
      title: 'Connecting…',
      detail: 'Checking the backend',
      tone: 'checking',
    };
  }
  const provider = readiness?.checks.llm_provider;
  return {
    title: 'Backend online',
    detail:
      provider?.configured === true
        ? `${provider.provider} / ${provider.model}`
        : 'Provider not configured',
    tone: provider?.configured === true ? 'online' : 'warning',
  };
}

export function Sidebar({
  open,
  mode,
  connectionStatus,
  readiness,
  conversations,
  status,
  error,
  activeView,
  activeConversationId,
  spaces,
  activeSpaceId,
  isLoggingOut,
  logoutError,
  onSelect,
  onNew,
  onShowToday,
  onShowChat,
  onShowSearch,
  onShowTasks,
  onShowResearch,
  onShowFiles,
  onShowGoogle,
  onShowWorkspace,
  onSelectSpace,
  onShowIntelligence,
  onShowMemory,
  onShowSystem,
  onShowPermissions,
  onShowSettings,
  onRetry,
  onClose,
  onLogout,
  onOpenPalette,
}: SidebarProps) {
  const asideRef = useRef<HTMLElement>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (open) {
      closeButtonRef.current?.focus();
    }
  }, [open]);

  const statusInfo = sidebarStatus(mode, connectionStatus, readiness);

  return (
    <aside
      id="conversation-sidebar"
      ref={asideRef}
      className={`sidebar ${open ? 'is-open' : ''}`}
      aria-label="Conversations and workspace"
      tabIndex={-1}
    >
      <div className="sidebar-head">
        <Brand />
        <button
          ref={closeButtonRef}
          type="button"
          className="icon-button sidebar-close"
          onClick={onClose}
          aria-label="Close navigation"
          title="Close navigation"
        >
          <CloseIcon size={19} />
        </button>
      </div>

      <nav className="sidebar-nav" aria-label="Workspace">
        <button
          type="button"
          className={`sidebar-nav-item ${activeView === 'today' ? 'is-active' : ''}`}
          onClick={onShowToday}
          aria-current={activeView === 'today' ? 'page' : undefined}
        >
          <HomeIcon size={16} />
          <span>Today</span>
        </button>
        <button
          type="button"
          className={`sidebar-nav-item ${activeView === 'chat' ? 'is-active' : ''}`}
          onClick={onShowChat}
          aria-current={activeView === 'chat' ? 'page' : undefined}
        >
          <ConversationIcon size={16} />
          <span>Chat</span>
        </button>
        <button
          type="button"
          className={`sidebar-nav-item ${activeView === 'search' ? 'is-active' : ''}`}
          onClick={onShowSearch}
          aria-current={activeView === 'search' ? 'page' : undefined}
        >
          <SearchIcon size={16} />
          <span>Search chats</span>
        </button>
        <button
          type="button"
          className={`sidebar-nav-item ${activeView === 'workspace' ? 'is-active' : ''}`}
          onClick={onShowWorkspace}
          aria-current={activeView === 'workspace' ? 'page' : undefined}
        >
          <FilesIcon size={16} />
          <span>Workspace</span>
        </button>
        <button
          type="button"
          className={`sidebar-nav-item ${activeView === 'tasks' ? 'is-active' : ''}`}
          onClick={onShowTasks}
          aria-current={activeView === 'tasks' ? 'page' : undefined}
        >
          <TaskIcon size={16} />
          <span>Tasks</span>
        </button>
        <button
          type="button"
          className={`sidebar-nav-item ${activeView === 'research' ? 'is-active' : ''}`}
          onClick={onShowResearch}
          aria-current={activeView === 'research' ? 'page' : undefined}
        >
          <ResearchIcon size={16} />
          <span>Research</span>
        </button>
        <button
          type="button"
          className={`sidebar-nav-item ${activeView === 'files' ? 'is-active' : ''}`}
          onClick={onShowFiles}
          aria-current={activeView === 'files' ? 'page' : undefined}
        >
          <FilesIcon size={16} />
          <span>Files</span>
        </button>
        <button
          type="button"
          className={`sidebar-nav-item ${activeView === 'google' ? 'is-active' : ''}`}
          onClick={onShowGoogle}
          aria-current={activeView === 'google' ? 'page' : undefined}
        >
          <GoogleIcon size={16} />
          <span>Google</span>
        </button>
        <button
          type="button"
          className={`sidebar-nav-item ${activeView === 'memory' ? 'is-active' : ''}`}
          onClick={onShowMemory}
          aria-current={activeView === 'memory' ? 'page' : undefined}
        >
          <MemoryIcon size={16} />
          <span>Memory</span>
        </button>
        <button
          type="button"
          className={`sidebar-nav-item ${activeView === 'intelligence' ? 'is-active' : ''}`}
          onClick={onShowIntelligence}
          aria-current={activeView === 'intelligence' ? 'page' : undefined}
        >
          <SparkIcon size={16} />
          <span>Intelligence</span>
        </button>
        <button
          type="button"
          className={`sidebar-nav-item ${activeView === 'permissions' ? 'is-active' : ''}`}
          onClick={onShowPermissions}
          aria-current={activeView === 'permissions' ? 'page' : undefined}
        >
          <ShieldIcon size={16} />
          <span>Permissions</span>
        </button>
        <button
          type="button"
          className={`sidebar-nav-item ${activeView === 'settings' ? 'is-active' : ''}`}
          onClick={onShowSettings}
          aria-current={activeView === 'settings' ? 'page' : undefined}
        >
          <SettingsIcon size={16} />
          <span>Settings</span>
        </button>
        <button
          type="button"
          className={`sidebar-nav-item ${activeView === 'system' ? 'is-active' : ''}`}
          onClick={onShowSystem}
          aria-current={activeView === 'system' ? 'page' : undefined}
        >
          <SystemIcon size={16} />
          <span>System</span>
        </button>
      </nav>

      <button type="button" className="new-chat-button" onClick={onNew}>
        <PlusIcon size={17} />
        <span>New conversation</span>
      </button>

      {spaces.length > 0 && (
        <label className="sidebar-space-select">
          <span>Active space</span>
          <select
            value={activeSpaceId ?? ''}
            onChange={(event) => onSelectSpace(event.target.value || null)}
            aria-label="Active space"
          >
            <option value="">Global only (no space)</option>
            {spaces.map((space) => (
              <option key={space.id} value={space.id}>
                {space.name}
              </option>
            ))}
          </select>
        </label>
      )}

      <button
        type="button"
        className="sidebar-palette-trigger"
        onClick={onOpenPalette}
        aria-label="Open command palette (Ctrl or Command plus K)"
      >
        <SearchIcon size={15} />
        <span>Jump to…</span>
        <kbd className="shortcut-hint">Ctrl K</kbd>
      </button>

      <div className="sidebar-section-head">
        <span>Recent conversations</span>
        {status === 'ready' && conversations.length > 0 && (
          <span className="count-badge" aria-label={`${conversations.length} conversations`}>
            {conversations.length}
          </span>
        )}
      </div>

      <div className="conversation-scroll">
        {status === 'loading' && <ConversationSkeleton />}

        {status === 'error' && (
          <InlineError
            title="Could not load conversations"
            message={error ?? 'Try again in a moment.'}
            onRetry={onRetry}
          />
        )}

        {status === 'ready' && conversations.length === 0 && (
          <InlineEmpty
            icon={<ConversationIcon size={20} />}
            title="No conversations yet"
            description="Start a chat and it will appear here."
            actionLabel="Start a conversation"
            onAction={onNew}
          />
        )}

        {status === 'ready' && conversations.length > 0 && (
          <nav aria-label="Conversation history">
            <ul className="conversation-list">
              {conversations.map((conversation) => {
                const isActive = conversation.id === activeConversationId;
                return (
                  <li key={conversation.id}>
                    <button
                      type="button"
                      className={`conversation-item ${isActive ? 'is-active' : ''}`}
                      onClick={() => onSelect(conversation.id)}
                      aria-current={isActive ? 'true' : undefined}
                      title={conversation.title}
                    >
                      <span className="conversation-item-icon" aria-hidden="true">
                        <ConversationIcon size={16} />
                      </span>
                      <span className="conversation-item-copy">
                        <span className="conversation-title">{conversation.title}</span>
                        <time
                          className="conversation-time"
                          dateTime={conversation.updated_at}
                          title={fullTimestamp(conversation.updated_at)}
                        >
                          {formatRelativeDate(conversation.updated_at)}
                        </time>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </nav>
        )}
      </div>

      <div className="sidebar-footer">
        <div className="sidebar-status-card">
          <span
            className={`status-dot status-dot--${statusInfo.tone}`}
            aria-hidden="true"
          />
          <div className="sidebar-status-copy">
            <strong>{statusInfo.title}</strong>
            <span title={statusInfo.detail}>{statusInfo.detail}</span>
          </div>
        </div>

        {mode === 'live' && (
          <>
            {logoutError && (
              <p className="sidebar-error" role="alert">
                {logoutError}
              </p>
            )}
            <button
              type="button"
              className="logout-button"
              onClick={onLogout}
              disabled={isLoggingOut}
            >
              <LogOutIcon size={16} />
              <span>{isLoggingOut ? 'Signing out…' : 'Sign out'}</span>
            </button>
          </>
        )}

        {mode === 'demo' && (
          <p className="sidebar-demo-note">Demo data resets when this page reloads.</p>
        )}
      </div>
    </aside>
  );
}
