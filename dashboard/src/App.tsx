import { useEffect } from 'react';
import type { AthenaApi } from './api/types';
import { ChatLanding } from './components/ChatLanding';
import { ChatView } from './components/ChatView';
import {
  AccessDeniedView,
  BootScreen,
  DemoBanner,
  NoticeBanner,
} from './components/Feedback';
import { SparkIcon } from './components/Icons';
import { LoginScreen } from './components/LoginScreen';
import { Sidebar } from './components/Sidebar';
import { Topbar } from './components/Topbar';
import { useAthenaApp } from './hooks/useAthenaApp';
import { useTheme } from './hooks/useTheme';

interface AppProps {
  api: AthenaApi;
}

export function App({ api }: AppProps) {
  const app = useAthenaApp(api);
  const { theme, toggleTheme } = useTheme();

  useEffect(() => {
    if (!app.sidebarOpen) {
      return;
    }
    document.body.classList.add('nav-open');
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        app.closeSidebar();
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => {
      document.body.classList.remove('nav-open');
      window.removeEventListener('keydown', handleKeyDown);
    };
  }, [app.sidebarOpen, app.closeSidebar, app]);

  if (app.authStatus === 'checking' || app.authStatus === 'error') {
    return <BootScreen error={app.authStatus === 'error' ? app.bootError : null} onRetry={app.retrySessionCheck} />;
  }

  if (app.authStatus === 'unauthenticated') {
    return (
      <LoginScreen
        mode={app.mode}
        connectionStatus={app.connectionStatus}
        readiness={app.readiness}
        statusError={app.statusError}
        sessionNotice={app.sessionNotice}
        loginError={app.loginError}
        isLoggingIn={app.isLoggingIn}
        onLogin={app.login}
        onClearLoginError={app.clearLoginError}
        onRetryStatus={app.retryStatus}
      />
    );
  }

  const provider = app.readiness?.checks.llm_provider;
  const isConversation = app.activeConversationId !== null;
  const title = isConversation
    ? (app.activeConversation?.title ?? 'Conversation')
    : 'New conversation';
  const eyebrow = isConversation ? 'Conversation' : 'Chat';

  return (
    <div className={`app-shell ${app.sidebarOpen ? 'sidebar-open' : ''}`}>
      <a className="skip-link" href="#main-content">
        Skip to chat
      </a>

      <Sidebar
        open={app.sidebarOpen}
        mode={app.mode}
        connectionStatus={app.connectionStatus}
        readiness={app.readiness}
        conversations={app.conversations}
        status={app.conversationsStatus}
        error={app.conversationsError}
        activeConversationId={app.activeConversationId}
        isLoggingOut={app.isLoggingOut}
        logoutError={app.logoutError}
        onSelect={app.selectConversation}
        onNew={app.startNewConversation}
        onRetry={app.retryConversations}
        onClose={app.closeSidebar}
        onLogout={() => {
          void app.logout();
        }}
      />
      <button
        type="button"
        className="sidebar-scrim"
        aria-label="Close navigation"
        aria-hidden="true"
        tabIndex={-1}
        onClick={app.closeSidebar}
      />

      <div className="workspace">
        <Topbar
          title={title}
          eyebrow={eyebrow}
          isConversation={isConversation}
          mode={app.mode}
          connectionStatus={app.connectionStatus}
          readiness={app.readiness}
          sidebarOpen={app.sidebarOpen}
          theme={theme}
          onOpenSidebar={app.openSidebar}
          onToggleTheme={toggleTheme}
        />

        <div className="banners">
          {app.mode === 'demo' && <DemoBanner />}

          {app.mode === 'live' &&
            app.connectionStatus === 'offline' && (
              <NoticeBanner
                tone="danger"
                title="Backend unreachable"
                message={
                  app.statusError ??
                  'Could not reach the ATHENA backend. Check that it is running on 127.0.0.1:8000 and that this dashboard origin is allowed.'
                }
                actionLabel="Retry"
                onAction={app.retryStatus}
              />
            )}

          {app.mode === 'live' &&
            app.connectionStatus === 'online' &&
            app.readiness &&
            !app.readiness.checks.database.ok && (
              <NoticeBanner
                tone="warning"
                title="Backend storage unavailable"
                message="The database readiness check failed. Conversations and replies may be unavailable until this is resolved."
                actionLabel="Recheck"
                onAction={app.retryStatus}
              />
            )}

          {app.mode === 'live' &&
            app.connectionStatus === 'online' &&
            app.readiness &&
            app.readiness.checks.database.ok &&
            provider !== undefined &&
            !provider.configured && (
              <NoticeBanner
                tone="warning"
                title="LLM provider not configured"
                message={`The backend reports ${provider.provider} / ${provider.model}, but it has no provider credentials. Add a provider key to the backend environment and restart it to enable chat.`}
                actionLabel="Recheck"
                onAction={app.retryStatus}
                icon={<SparkIcon size={18} />}
              />
            )}
        </div>

        <main id="main-content" className="main-content" tabIndex={-1}>
          {app.accessError ? (
            <AccessDeniedView
              code={app.accessError.code}
              message={app.accessError.message}
              onRetry={app.dismissAccessErrorAndRetry}
            />
          ) : app.activeConversationId ? (
            <ChatView
              key={app.activeConversationId}
              messages={app.messages}
              messagesStatus={app.messagesStatus}
              messagesError={app.messagesError}
              isStreaming={app.isStreaming}
              isStarting={app.isStarting}
              canChat={app.canChat}
              unavailableReason={app.chatUnavailableReason}
              chatError={app.chatError}
              onSend={(content) => {
                void app.sendMessage(content);
              }}
              onStop={app.stopGeneration}
              onRetryMessages={app.reloadActiveConversation}
              onRetryChat={app.retryChatMessage}
              onReloadChat={app.reloadActiveConversation}
              onDismissChatError={app.dismissChatError}
            />
          ) : (
            <ChatLanding
              mode={app.mode}
              canChat={app.canChat}
              unavailableReason={app.chatUnavailableReason}
              isStreaming={app.isStreaming}
              isStarting={app.isStarting}
              chatError={app.chatError}
              focusSignal={app.focusComposerNonce}
              onSend={(content) => {
                void app.sendMessage(content);
              }}
              onStop={app.stopGeneration}
              onRetryChat={app.retryChatMessage}
              onReloadChat={app.reloadActiveConversation}
              onDismissChatError={app.dismissChatError}
            />
          )}
        </main>

        <div className="sr-only" role="status" aria-live="polite" aria-atomic="true">
          {app.announcement}
        </div>
      </div>
    </div>
  );
}
