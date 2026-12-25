import { lazy, Suspense, useEffect, useState } from 'react';
import type { AthenaApi } from './api/types';
import { ChatLanding } from './components/ChatLanding';
import { CommandPalette } from './components/CommandPalette';
import { MobileTabBar } from './components/MobileTabBar';
import { NotificationPanel } from './components/NotificationPanel';
import { ActivityToast } from './components/ActivityToast';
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
import { getApiOriginWarning } from './config';
import { useAthenaApp } from './hooks/useAthenaApp';
import { useTheme } from './hooks/useTheme';
import type { SmartInputTarget } from './lib/smartInput';
import { conversationApprovals } from './lib/approvals';

const TodayPage = lazy(() =>
  import('./components/TodayPage').then((module) => ({
    default: module.TodayPage,
  })),
);
const TasksPage = lazy(() =>
  import('./components/TasksPage').then((module) => ({
    default: module.TasksPage,
  })),
);
const ResearchPage = lazy(() =>
  import('./components/ResearchPage').then((module) => ({
    default: module.ResearchPage,
  })),
);
const FilesPage = lazy(() =>
  import('./components/FilesPage').then((module) => ({
    default: module.FilesPage,
  })),
);
const SystemPage = lazy(() =>
  import('./components/SystemPage').then((module) => ({
    default: module.SystemPage,
  })),
);
const GooglePage = lazy(() =>
  import('./components/GooglePage').then((module) => ({
    default: module.GooglePage,
  })),
);
const WorkspacePage = lazy(() =>
  import('./components/WorkspacePage').then((module) => ({
    default: module.WorkspacePage,
  })),
);
const IntelligencePage = lazy(() =>
  import('./components/IntelligencePage').then((module) => ({
    default: module.IntelligencePage,
  })),
);
const MemoryPage = lazy(() =>
  import('./components/MemoryPage').then((module) => ({
    default: module.MemoryPage,
  })),
);
const PermissionsPage = lazy(() =>
  import('./components/PermissionsPage').then((module) => ({
    default: module.PermissionsPage,
  })),
);
const SettingsPage = lazy(() =>
  import('./components/SettingsPage').then((module) => ({
    default: module.SettingsPage,
  })),
);
const StyleguidePage = lazy(() =>
  import('./components/StyleguidePage').then((module) => ({
    default: module.StyleguidePage,
  })),
);
const SearchPage = lazy(() =>
  import('./components/SearchPage').then((module) => ({
    default: module.SearchPage,
  })),
);

interface AppProps {
  api: AthenaApi;
  apiBaseUrl?: string;
}

export function App({ api, apiBaseUrl }: AppProps) {
  const app = useAthenaApp(api);
  const navigateSmartInput = (target: SmartInputTarget) => {
    if (target === 'memory') {
      app.showMemory();
    } else if (target === 'files') {
      app.showFiles();
    } else {
      app.showGoogle();
    }
  };
  const { theme: themePreference, resolvedTheme, setTheme, toggleTheme } = useTheme();
  const [paletteOpen, setPaletteOpen] = useState(false);
  const styleguideEnabled =
    import.meta.env.DEV || import.meta.env.VITE_ATHENA_DEMO_MODE === 'true';
  const [styleguideOpen, setStyleguideOpen] = useState(
    () =>
      styleguideEnabled &&
      typeof window !== 'undefined' &&
      new URLSearchParams(window.location.search).has('styleguide'),
  );
  const closeStyleguide = () => {
    setStyleguideOpen(false);
    if (typeof window !== 'undefined' && window.location.search.includes('styleguide')) {
      const url = new URL(window.location.href);
      url.searchParams.delete('styleguide');
      window.history.replaceState({}, '', `${url.pathname}${url.search}${url.hash}`);
    }
  };
  const apiOriginWarning =
    apiBaseUrl && typeof window !== 'undefined'
      ? getApiOriginWarning(apiBaseUrl, window.location.origin)
      : null;

  useEffect(() => {
    if (typeof window === 'undefined' || app.authStatus !== 'authenticated') {
      return;
    }
    const openViewTarget = (target: string): boolean => {
      switch (target) {
        case 'today':
          app.showToday();
          return true;
        case 'chat':
          app.showChat();
          return true;
        case 'search':
          app.showSearch();
          return true;
        case 'workspace':
          app.showWorkspace();
          return true;
        case 'tasks':
          app.showTasks();
          return true;
        case 'research':
          app.showResearch();
          return true;
        case 'files':
          app.showFiles();
          return true;
        case 'memory':
          app.showMemory();
          return true;
        case 'intelligence':
          app.showIntelligence();
          return true;
        case 'system':
          app.showSystem();
          return true;
        case 'google':
          app.showGoogle();
          return true;
        case 'permissions':
          app.showPermissions();
          return true;
        case 'settings':
          app.showSettings();
          return true;
        default:
          return false;
      }
    };
    const params = new URLSearchParams(window.location.search);
    const view = params.get('view');
    if (view && openViewTarget(view)) {
      params.delete('view');
      const query = params.toString();
      window.history.replaceState(
        {},
        '',
        `${window.location.pathname}${query ? `?${query}` : ''}${window.location.hash}`,
      );
    }
    const handleNotificationClick = (event: MessageEvent) => {
      if (event.origin !== window.location.origin) {
        return;
      }
      const data = event.data as { type?: unknown; target?: unknown } | null;
      if (
        data &&
        data.type === 'athena:notification-click' &&
        typeof data.target === 'string'
      ) {
        openViewTarget(data.target);
      }
    };
    window.addEventListener('message', handleNotificationClick);
    return () => window.removeEventListener('message', handleNotificationClick);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [app.authStatus]);

  useEffect(() => {
    const handlePaletteKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setPaletteOpen((open) => !open);
      }
    };
    window.addEventListener('keydown', handlePaletteKey);
    return () => window.removeEventListener('keydown', handlePaletteKey);
  }, []);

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
        apiOriginWarning={apiOriginWarning}
        loginError={app.loginError}
        isLoggingIn={app.isLoggingIn}
        onLogin={app.login}
        onClearLoginError={app.clearLoginError}
        onRetryStatus={app.retryStatus}
      />
    );
  }

  const provider = app.readiness?.checks.llm_provider;
  const composerDocumentMentions = app.uploads.map((item) => ({
    id: item.id,
    display_name: item.display_name,
    status: item.status,
  }));
  const handleComposerUpload = async (file: File) => {
    const uploaded = await app.uploadDocument(file);
    if (!uploaded) {
      return;
    }
    const token = `@${uploaded.display_name}`;
    const draft = app.composerDraft;
    if (draft.includes(token)) {
      return;
    }
    const trimmed = draft.replace(/\s+$/, '');
    app.updateComposerDraft(trimmed ? `${trimmed} ${token} ` : `${token} `);
  };
  const isToday = app.activeView === 'today';
  const isSearch = app.activeView === 'search';
  const isIntelligence = app.activeView === 'intelligence';
  const isMemory = app.activeView === 'memory';
  const isTasks = app.activeView === 'tasks';
  const isResearch = app.activeView === 'research';
  const isFiles = app.activeView === 'files';
  const isGoogle = app.activeView === 'google';
  const isWorkspace = app.activeView === 'workspace';
  const isSystem = app.activeView === 'system';
  const isPermissions = app.activeView === 'permissions';
  const isSettings = app.activeView === 'settings';
  const isConversation =
    !styleguideOpen &&
    !isToday &&
    !isSearch &&
    !isIntelligence &&
    !isMemory &&
    !isTasks &&
    !isResearch &&
    !isFiles &&
    !isGoogle &&
    !isWorkspace &&
    !isSystem &&
    !isPermissions &&
    !isSettings &&
    app.activeConversationId !== null;
  const title = styleguideOpen
    ? 'Styleguide'
    : isToday
      ? 'Today'
      : isSearch
        ? 'Search'
      : isIntelligence
    ? 'Intelligence'
    : isMemory
      ? 'Memory'
      : isTasks
        ? 'Tasks'
        : isResearch
          ? 'Research'
          : isFiles
            ? 'Files'
            : isGoogle
              ? 'Google'
              : isWorkspace
                ? 'Workspace'
                : isSystem
                ? 'System'
                : isPermissions
                ? 'Permissions'
                : isSettings
                ? 'Settings'
                : isConversation
                  ? (app.activeConversation?.title ?? 'Conversation')
                  : 'New conversation';
  const eyebrow = styleguideOpen
    ? 'Design system'
    : isToday
      ? 'Daily overview'
      : isSearch
        ? 'Past conversations'
      : isIntelligence
    ? 'Model routing'
    : isMemory
      ? 'Long-term memory'
      : isTasks
        ? 'Personal productivity'
        : isResearch
          ? 'Source-linked research'
          : isFiles
            ? 'Allowlisted files'
            : isGoogle
              ? 'Connected services'
              : isWorkspace
                ? 'Spaces, capture and briefings'
                : isSystem
                ? 'Monitoring and reliability'
                : isPermissions
                ? 'Trust and control'
                : isSettings
                ? 'Preferences and maintenance'
                : isConversation
                  ? 'Conversation'
                  : 'Chat';
  const providerReason = provider?.reason ?? null;
  const providerBannerTitle =
    providerReason === 'invalid_model_registry'
      ? 'Model registry invalid'
      : providerReason === 'no_enabled_model'
        ? 'No enabled model'
        : 'LLM provider not configured';
  const providerBannerMessage =
    providerReason === 'invalid_model_registry'
      ? 'The backend model registry is invalid. Fix config/models.yaml and restart the backend to enable routing.'
      : providerReason === 'no_enabled_model'
        ? 'The backend reports no enabled model. Enable a model in config/models.yaml and restart the backend to enable chat.'
        : provider
          ? `The backend reports ${provider.provider} / ${provider.model}, but it has no provider credentials. Add a provider key to the backend environment and restart it to enable chat.`
          : '';
  const voiceProps = {
    state: app.voiceState,
    level: app.voiceLevel,
    transcript: app.voiceTranscript,
    notice: app.voiceNotice,
    error: app.voiceError,
    ttsMode: app.voiceTtsMode,
    timings: app.voiceTimings,
    canUseVoice: app.canUseVoice,
    unavailableReason: app.voiceUnavailableReason,
    onPress: app.onVoicePress,
    onCancel: app.cancelVoiceInput,
    onDismissError: app.dismissVoiceError,
  };
  const chatRouting = {
    intelligence: app.intelligence,
    selectedModelKey: app.selectedModelKey,
    onSelectModel: (modelKey: string | null) => {
      void app.selectConversationModel(modelKey);
    },
    isBusy: app.isStreaming || app.isStarting,
    isUpdatingModel: app.isUpdatingConversationOverride,
    overrideError: app.overrideError,
  };

  return (
    <div
      className={`app-shell ${app.sidebarOpen ? 'sidebar-open' : ''} ${
        app.settingsPreferences.compact_mode ? 'app-shell--compact' : ''
      }`}
    >
      <a className="skip-link" href="#main-content">
        Skip to main content
      </a>

      <Sidebar
        open={app.sidebarOpen}
        mode={app.mode}
        connectionStatus={app.connectionStatus}
        readiness={app.readiness}
        conversations={app.conversations}
        status={app.conversationsStatus}
        error={app.conversationsError}
        activeView={app.activeView}
        activeConversationId={app.activeConversationId}
        spaces={app.spaces}
        activeSpaceId={app.activeSpaceId}
        isLoggingOut={app.isLoggingOut}
        logoutError={app.logoutError}
        onSelect={app.selectConversation}
        onNew={app.startNewConversation}
        onShowToday={app.showToday}
        onShowChat={app.showChat}
        onShowSearch={app.showSearch}
        onShowTasks={app.showTasks}
        onShowResearch={app.showResearch}
        onShowFiles={app.showFiles}
        onShowGoogle={app.showGoogle}
        onShowWorkspace={app.showWorkspace}
        onSelectSpace={(spaceId) => {
          void app.selectActiveSpace(spaceId);
        }}
        onShowIntelligence={app.showIntelligence}
        onShowMemory={app.showMemory}
        onShowSystem={app.showSystem}
        onShowPermissions={app.showPermissions}
        onShowSettings={app.showSettings}
        onRetry={app.retryConversations}
        onClose={app.closeSidebar}
        onLogout={() => {
          void app.logout();
        }}
        onOpenPalette={() => setPaletteOpen(true)}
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
          intelligence={app.intelligence}
          activeConversation={app.activeConversation}
          pendingModelKey={
            app.activeConversationId ? null : app.pendingModelKey
          }
          sidebarOpen={app.sidebarOpen}
          theme={resolvedTheme}
          onOpenSidebar={app.openSidebar}
          onOpenPalette={() => setPaletteOpen(true)}
          onToggleTheme={toggleTheme}
          notificationsSupported={app.notificationsSupported}
          notificationsOpen={app.notificationsOpen}
          unreadCount={app.unreadCount}
          onToggleNotifications={app.toggleNotifications}
        />

        <div className="banners">
          {app.mode === 'demo' && <DemoBanner />}

          {app.mode === 'live' && apiOriginWarning && (
            <NoticeBanner
              tone="warning"
              title="Dashboard and API origins differ"
              message={apiOriginWarning}
            />
          )}

          {app.mode === 'live' &&
            app.connectionStatus === 'offline' && (
              <NoticeBanner
                tone="danger"
                title="Backend unreachable"
                message={
                  app.statusError ??
                  'Could not reach the ATHENA backend. Check that it is running, that VITE_ATHENA_API_BASE_URL is correct and that this dashboard origin is allowed.'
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
                title={providerBannerTitle}
                message={providerBannerMessage}
                actionLabel="Recheck"
                onAction={app.retryStatus}
                icon={<SparkIcon size={18} />}
              />
            )}
          {app.reconnectNotice && (
            <NoticeBanner
              tone="warning"
              title="Reconnect Google"
              message={app.reconnectNotice.message}
              actionLabel="Open Google"
              onAction={app.showGoogle}
            />
          )}
          </div>

          <main id="main-content" className="main-content" tabIndex={-1}>
          <Suspense
            fallback={
              <div
                className="page-loading"
                role="status"
                aria-live="polite"
              >
                <div className="page-loading-skeleton" aria-hidden="true">
                  <span className="skeleton skeleton-line skeleton-line--short" />
                  <span className="skeleton skeleton-line skeleton-line--wide" />
                  <span className="skeleton skeleton-line skeleton-line--medium" />
                </div>
                <p>Loading page…</p>
              </div>
            }
          >
          {styleguideOpen ? (
            <StyleguidePage onClose={closeStyleguide} />
          ) : app.accessError ? (
            <AccessDeniedView
              code={app.accessError.code}
              message={app.accessError.message}
              onRetry={app.dismissAccessErrorAndRetry}
            />
          ) : isToday ? (
            <TodayPage
              timezone={app.timezone}
              dailyBriefing={app.dailyBriefing}
              briefingStatus={app.briefingStatus}
              briefingError={app.briefingError}
              tasks={app.tasks}
              taskStatus={app.taskStatus}
              taskError={app.taskError}
              reminders={app.reminders}
              reminderStatus={app.reminderStatus}
              reminderError={app.reminderError}
              googleStatus={app.googleStatusInfo}
              googleLoadStatus={app.googleLoadStatus}
              googleError={app.googleError}
              systemStatus={app.systemStatusInfo}
              systemLoadStatus={app.systemLoadStatus}
              systemError={app.systemError}
              searchUsage={app.searchUsage}
              searchUsageStatus={app.searchUsageStatus}
              searchUsageError={app.searchUsageError}
              onboardingSupported={app.settingsSupported}
              onboardingStatus={app.settingsStatus}
              onboardingError={app.settingsError}
              checklist={app.checklist}
              checklistBusy={app.checklistBusy}
              checklistError={app.checklistError}
              onRefreshOnboarding={() => {
                app.refreshSettings();
              }}
              onChecklistAction={(item) => {
                void app.runChecklistAction(item);
              }}
              onDismissChecklist={() => {
                void app.dismissChecklist();
              }}
              onCompleteOnboarding={() => {
                void app.completeOnboarding();
              }}
              onOpenSettings={app.showSettings}
              onRefreshBriefings={app.refreshBriefings}
              onRefreshTasks={app.refreshTodayTasks}
              onRefreshReminders={app.refreshReminders}
              onRefreshGoogle={app.refreshGoogle}
              onRefreshSystem={app.refreshSystem}
              onRefreshSearchUsage={app.refreshSearchUsage}
              onNewConversation={app.startNewConversation}
              onShowTasks={app.showTasks}
              onShowGoogle={app.showGoogle}
              onShowResearch={app.showResearch}
              onShowSystem={app.showSystem}
            />
          ) : isTasks ? (
            <TasksPage
              tasks={app.tasks}
              total={app.taskTotal}
              status={app.taskStatus}
              error={app.taskError}
              filters={app.taskFilters}
              actionError={app.taskActionError}
              isSavingTask={app.isSavingTask}
              taskBusyId={app.taskBusyId}
              reminders={app.reminders}
              reminderTotal={app.reminderTotal}
              reminderStatus={app.reminderStatus}
              reminderError={app.reminderError}
              isSavingReminder={app.isSavingReminder}
              reminderBusyId={app.reminderBusyId}
              dailyBriefing={app.dailyBriefing}
              weeklyBriefing={app.weeklyBriefing}
              briefingStatus={app.briefingStatus}
              briefingError={app.briefingError}
              timezone={app.timezone}
              focusNewTaskNonce={app.taskFocusNonce}
              onFiltersChange={app.updateTaskFilters}
              onRefreshTasks={app.refreshTasks}
              onRefreshReminders={app.refreshReminders}
              onRefreshBriefings={app.refreshBriefings}
              onClearActionError={app.clearTaskActionError}
              onCreateTask={app.createTask}
              onUpdateTask={app.updateTask}
              onCompleteTask={app.completeTask}
              onArchiveTask={app.archiveTask}
              onCreateReminder={app.createReminder}
              onCancelReminder={app.cancelReminder}
            />
          ) : isResearch ? (
            <ResearchPage
              statusInfo={app.researchStatusInfo}
              status={app.researchStatus}
              statusError={app.researchStatusError}
              actionError={app.researchActionError}
              sources={app.researchSources}
              sourcesTotal={app.researchSourcesTotal}
              sourcesStatus={app.researchSourcesStatus}
              sourcesError={app.researchSourcesError}
              filter={app.researchFilter}
              searchResult={app.researchSearchResult}
              isSearching={app.isSearchingResearch}
              readingUrl={app.readingResearchUrl}
              selectedSource={app.selectedResearchSource}
              detailStatus={app.researchDetailStatus}
              detailError={app.researchDetailError}
              selectedSourceIds={app.selectedResearchSourceIds}
              synthesis={app.researchSynthesis}
              isSynthesizing={app.isSynthesizing}
              mode={app.researchMode}
              askResult={app.researchAskResult}
              askProgress={app.researchAskProgress}
              askError={app.researchAskError}
              isAsking={app.isAskingResearch}
              runs={app.researchRuns}
              runsTotal={app.researchRunsTotal}
              runsStatus={app.researchRunsStatus}
              runsError={app.researchRunsError}
              openedRun={app.openedResearchRun}
              openingRunId={app.openingResearchRunId}
              onRefreshRuns={app.refreshResearchRuns}
              onOpenRun={app.openResearchRun}
              searchUsage={app.searchUsage}
              searchUsageStatus={app.searchUsageStatus}
              searchUsageError={app.searchUsageError}
              onModeChange={app.updateResearchMode}
              onClearAskError={app.clearResearchAskError}
              onAsk={app.runResearchAsk}
              onCancelAsk={app.cancelResearchAsk}
              onRefreshUsage={app.refreshSearchUsage}
              onFilterChange={app.updateResearchFilter}
              onClearActionError={app.clearResearchActionError}
              onRefreshStatus={app.refreshResearchStatus}
              onRefreshSources={app.refreshResearchSources}
              onSearch={app.searchResearch}
              onReadUrl={app.readResearchUrl}
              onSelectSource={app.selectResearchSource}
              onClearSelectedSource={app.clearSelectedResearchSource}
              onToggleSourceSelection={app.toggleResearchSourceSelection}
              onSynthesize={app.synthesizeResearch}
            />
          ) : isFiles ? (
            <FilesPage
              fileRoots={app.fileRoots}
              fileRootsStatus={app.fileRootsStatus}
              fileRootsError={app.fileRootsError}
              selectedRootId={app.selectedFileRootId}
              relativePath={app.fileRelativePath}
              directory={app.fileDirectory}
              directoryStatus={app.fileDirectoryStatus}
              directoryError={app.fileDirectoryError}
              actionError={app.fileActionError}
              isProcessingFile={app.isProcessingFile}
              documents={app.documents}
              documentTotal={app.documentTotal}
              documentsStatus={app.documentsStatus}
              documentsError={app.documentsError}
              documentsRootFilter={app.documentsRootFilter}
              selectedDocument={app.selectedDocument}
              documentDetailStatus={app.documentDetailStatus}
              documentDetailError={app.documentDetailError}
              documentSearchResult={app.documentSearchResult}
              isSearchingDocuments={app.isSearchingDocuments}
              documentAnalysis={app.documentAnalysis}
              isAnalyzingDocument={app.isAnalyzingDocument}
              documentSummary={app.documentSummary}
              isSummarizingDocument={app.isSummarizingDocument}
              isDeletingDocumentId={app.isDeletingDocumentId}
              uploads={app.uploads}
              uploadTotal={app.uploadTotal}
              uploadsStatus={app.uploadsStatus}
              uploadsError={app.uploadsError}
              uploadLibrary={app.uploadLibrary}
              isUploadingDocuments={app.isUploadingDocuments}
              uploadSearchResult={app.uploadSearchResult}
              isSearchingUploads={app.isSearchingUploads}
              onRefreshUploads={app.refreshUploads}
              onUploadDocument={app.uploadDocument}
              onSelectUpload={app.selectUpload}
              onSearchUploads={app.searchUploads}
              onClearUploadSearch={app.clearUploadSearch}
              onClearActionError={app.clearFileActionError}
              onRefreshRoots={app.refreshFileRoots}
              onRefreshDirectory={app.refreshFileDirectory}
              onSelectRoot={app.selectFileRoot}
              onOpenDirectory={app.openFileDirectory}
              onRefreshDocuments={app.refreshDocuments}
              onDocumentsRootFilterChange={app.updateDocumentsRootFilter}
              onProcessFile={app.processFile}
              onSelectDocument={app.selectDocument}
              onClearSelectedDocument={app.clearSelectedDocument}
              onSearchDocuments={app.searchDocuments}
              onClearDocumentSearch={app.clearDocumentSearch}
              onAnalyzeDocument={app.analyzeDocument}
              onSummarizeDocument={app.summarizeDocument}
              onDeleteDocument={app.deleteDocument}
            />
          ) : isWorkspace ? (
            <WorkspacePage
              spaces={app.spaces}
              spacesStatus={app.spacesStatus}
              spacesError={app.spacesError}
              activeSpaceId={app.activeSpaceId}
              actionError={app.workspaceActionError}
              isSavingSpace={app.isSavingSpace}
              spaceBusyId={app.spaceBusyId}
              onClearActionError={app.clearWorkspaceActionError}
              onRefreshSpaces={() => {
                void app.refreshSpaces();
              }}
              onSelectActiveSpace={app.selectActiveSpace}
              onCreateSpace={app.createSpace}
              onUpdateSpace={app.updateSpace}
              onDeleteSpace={app.deleteSpace}
              captureStatus={app.captureStatus}
              captureLoadStatus={app.captureLoadStatus}
              captureError={app.captureError}
              captureNotice={app.captureNotice}
              isUpdatingCapture={app.isUpdatingCapture}
              isPollingCapture={app.isPollingCapture}
              onRefreshCapture={() => {
                void app.refreshCaptureStatus();
              }}
              onUpdateCaptureSettings={app.updateCaptureSettings}
              onPollCapture={app.pollCapture}
              onClearCaptureNotice={app.clearCaptureNotice}
              inboxItems={app.inboxItems}
              inboxStatus={app.inboxStatus}
              inboxError={app.inboxError}
              inboxBusyId={app.inboxBusyId}
              onRefreshInbox={() => {
                void app.refreshInbox();
              }}
              onUpdateInboxItem={app.updateInboxItem}
              briefingItems={app.briefingItems}
              briefingItemsStatus={app.briefingItemsStatus}
              briefingItemsError={app.briefingItemsError}
              isRefreshingBriefingItems={app.isRefreshingBriefingItems}
              briefingItemsBusyId={app.briefingItemsBusyId}
              onRefreshBriefingItems={app.refreshBriefingItems}
              onDismissBriefingItem={app.dismissBriefingItem}
            />
          ) : isSystem ? (
            <SystemPage
              mode={app.mode}
              statusInfo={app.systemStatusInfo}
              status={app.systemLoadStatus}
              error={app.systemError}
              onRefresh={app.refreshSystem}
            />
          ) : isPermissions ? (
            <PermissionsPage
              permissions={app.permissions}
              status={app.permissionsStatus}
              error={app.permissionsError}
              toolPolicy={app.toolPolicy}
              toolPolicyStatus={app.toolPolicyStatus}
              toolPolicyError={app.toolPolicyError}
              trustBusyTool={app.trustBusyTool}
              trustActionError={app.trustActionError}
              isDisconnectingGoogle={app.isDisconnectingGoogle}
              googleActionError={app.googleActionError}
              onRefresh={app.refreshPermissions}
              onRefreshToolPolicy={app.retryToolPolicy}
              onGrantTrust={app.grantTrust}
              onRevokeTrust={app.revokeTrust}
              onDisconnectGoogle={app.disconnectGoogle}
              onOpenGoogle={app.showGoogle}
            />
          ) : isSettings ? (
            <SettingsPage
              key={`${app.settingsPreferences.default_view}-${
                app.settingsPreferences.compact_mode ? 'compact' : 'comfortable'
              }-${JSON.stringify(app.styleNotes)}`}
              mode={app.mode}
              settingsSupported={app.settingsSupported}
              preferences={app.settingsPreferences}
              status={app.settingsStatus}
              error={app.settingsError}
              preferencesBusy={app.preferencesBusy}
              preferencesError={app.preferencesError}
              styleNotes={app.styleNotes}
              styleNotesBusy={app.styleNotesBusy}
              styleNotesError={app.styleNotesError}
              checklist={app.checklist}
              checklistBusy={app.checklistBusy}
              checklistError={app.checklistError}
              settingsFocusSection={app.settingsFocusSection}
              settingsFocusNonce={app.settingsFocusNonce}
              searchCache={app.searchCache}
              isClearingSearchCache={app.isClearingSearchCache}
              maintenanceError={app.maintenanceError}
              maintenanceNotice={app.maintenanceNotice}
              devices={app.devices}
              devicesStatus={app.devicesStatus}
              devicesError={app.devicesError}
              devicesActionError={app.devicesActionError}
              deviceBusyId={app.deviceBusyId}
              isRevokingOtherDevices={app.isRevokingOtherDevices}
              models={app.intelligence?.registry.models ?? []}
              providerTestStates={app.providerTestStates}
              pushSupported={app.pushSupported}
              pushStatus={app.pushStatus}
              pushLoadStatus={app.pushLoadStatus}
              pushError={app.pushError}
              pushActionError={app.pushActionError}
              pushNotice={app.pushNotice}
              pushBusy={app.pushBusy}
              pushRemovingId={app.pushRemovingId}
              pushPermission={app.pushPermission}
              pushBrowser={app.pushBrowser}
              pushEnableSupported={app.pushEnableSupported}
              onRefreshPush={() => {
                void app.refreshPushStatus();
              }}
              onEnablePush={app.enablePushNotifications}
              onDisablePush={app.disablePushNotifications}
              onRemovePushSubscription={app.removePushSubscription}
              onSendPushTest={app.sendPushTest}
              onClearPushActionError={app.clearPushActionError}
              onClearPushNotice={app.clearPushNotice}
              googleConnected={
                app.googleStatusInfo?.connected ??
                app.permissions?.google.connected ??
                false
              }
              onRefresh={app.refreshSettings}
              onRefreshDevices={() => {
                void app.refreshDevices();
              }}
              onSavePreferences={app.savePreferences}
              onSaveStyleNotes={app.saveStyleNotes}
              onDismissChecklist={app.dismissChecklist}
              onRestoreChecklist={app.restoreChecklist}
              onChecklistAction={(item) => {
                void app.runChecklistAction(item);
              }}
              onClearSettingsFocus={app.clearSettingsFocus}
              onConnectGoogle={() => {
                void app.connectGoogle();
              }}
              onClearSearchCache={app.clearSearchCache}
              onRenameDevice={app.renameDevice}
              onRevokeDevice={app.revokeDevice}
              onRevokeOtherDevices={app.revokeOtherDevices}
              onTestProvider={app.runProviderTestFromSettings}
              onOpenGoogle={app.showGoogle}
              onOpenPermissions={app.showPermissions}
              onOpenIntelligence={app.showIntelligence}
              onClearMaintenanceNotice={app.clearMaintenanceNotice}
            />
          ) : isGoogle ? (
            <GooglePage
              statusInfo={app.googleStatusInfo}
              status={app.googleLoadStatus}
              error={app.googleError}
              actionError={app.googleActionError}
              notice={app.googleNotice}
              audit={app.googleAudit}
              auditTotal={app.googleAuditTotal}
              auditStatus={app.googleAuditStatus}
              auditError={app.googleAuditError}
              isStartingOAuth={app.isStartingGoogleOAuth}
              isDisconnecting={app.isDisconnectingGoogle}
              consentBusyService={app.googleConsentBusyService}
              checkBusyService={app.googleCheckBusyService}
              checkResults={app.googleCheckResults}
              onRefresh={app.refreshGoogle}
              onConnect={app.connectGoogle}
              onDisconnect={app.disconnectGoogle}
              onToggleConsent={app.updateGoogleConsent}
              onCheckService={app.checkGoogleService}
              onClearActionError={app.clearGoogleActionError}
              onDismissNotice={app.dismissGoogleNotice}
            />
          ) : isIntelligence ? (
            <IntelligencePage
              intelligence={app.intelligence}
              status={app.intelligenceStatus}
              error={app.intelligenceError}
              errorCode={app.intelligenceErrorCode}
              actionError={app.intelligenceActionError}
              isUpdatingMode={app.isUpdatingMode}
              isUpdatingTaskRoute={app.isUpdatingTaskRoute}
              modelTestStates={app.modelTestStates}
              onRefresh={app.retryIntelligence}
              onSetMode={app.updateRoutingMode}
              onSetTaskRoute={app.updateTaskRoute}
              onTestModel={(modelKey) => {
                void app.runModelTest(modelKey);
              }}
              onClearActionError={app.clearIntelligenceActionError}
              customProvider={app.customProvider}
              customProviderStatus={app.customProviderStatus}
              customProviderError={app.customProviderError}
              isSavingCustomProvider={app.isSavingCustomProvider}
              isFetchingCustomModels={app.isFetchingCustomModels}
              onCreateCustomProviderConnection={app.createCustomProviderConnection}
              onUpdateCustomProviderConnection={app.updateCustomProviderConnection}
              onRemoveCustomProviderConnection={app.removeCustomProviderConnection}
              onAddCustomProviderModels={app.addCustomProviderModels}
              onUpdateCustomProviderModel={app.updateCustomProviderModel}
              onRemoveCustomProviderModel={app.removeCustomProviderModel}
              onFetchCustomProviderModels={app.fetchCustomProviderModels}
              onRefreshCustomProvider={app.retryCustomProvider}
              onClearCustomProviderError={app.clearCustomProviderError}
              toolPolicy={app.toolPolicy}
              toolPolicyStatus={app.toolPolicyStatus}
              toolPolicyError={app.toolPolicyError}
              onRefreshToolPolicy={app.retryToolPolicy}
            />
          ) : isMemory ? (
            <MemoryPage
              memories={app.memories}
              total={app.memoryTotal}
              filters={app.memoryFilters}
              status={app.memoryStatus}
              error={app.memoryError}
              actionError={app.memoryActionError}
              selectedMemory={app.selectedMemory}
              selectedHistory={app.memoryHistory}
              detailStatus={app.memoryDetailStatus}
              detailError={app.memoryDetailError}
              isSaving={app.isSavingMemory}
              isDeletingMemoryId={app.isDeletingMemoryId}
              isExporting={app.isExportingMemory}
              onFiltersChange={app.updateMemoryFilters}
              onRefresh={app.refreshMemories}
              onSelectMemory={app.selectMemory}
              onClearSelection={app.clearSelectedMemory}
              onCreate={async (values) =>
                app.createMemory({
                  category: values.category,
                  content: values.content,
                  subject: values.subject,
                  confidence: values.confidence,
                })
              }
              onUpdate={async (memoryId, values) =>
                app.updateMemory(memoryId, {
                  category: values.category,
                  content: values.content,
                  subject: values.subject,
                  confidence: values.confidence,
                })
              }
              onDelete={app.deleteMemory}
              onExport={app.exportMemories}
              onClearActionError={app.clearMemoryActionError}
            />
          ) : isSearch ? (
            <SearchPage
              api={api}
              activeSpaceId={app.activeSpaceId}
              onJumpToMessage={app.openConversationAtMessage}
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
              routing={chatRouting}
              voice={voiceProps}
              toolsEnabled={app.toolsEnabled}
              onToggleTools={app.toggleToolsEnabled}
              toolApprovals={conversationApprovals(
                app.toolApprovals,
                app.messages,
                app.activeConversationId,
              )}
              approvalBusyId={app.approvalBusyId}
              approvalActionError={app.approvalActionError}
              onApproveApproval={(approvalId) => {
                void app.resolveToolApproval(approvalId, 'approve');
              }}
              onRejectApproval={(approvalId) => {
                void app.resolveToolApproval(approvalId, 'reject');
              }}
              onExecuteApproval={(approvalId) => {
                void app.resolveToolApproval(approvalId, 'execute');
              }}
              onExpireApproval={(approvalId) => {
                void app.expireToolApproval(approvalId);
              }}
              draft={app.composerDraft}
              onDraftChange={app.updateComposerDraft}
              initialScrollTop={app.restoredScrollTop}
              focusMessageId={app.jumpMessageId}
              onScrollOffset={app.saveScrollOffset}
              onSend={(content) => {
                void app.sendMessage(content);
              }}
              onStop={app.stopGeneration}
              onRetryMessages={app.reloadActiveConversation}
              onRetryChat={app.retryChatMessage}
              onReloadChat={app.reloadActiveConversation}
              onDismissChatError={app.dismissChatError}
              onNavigate={navigateSmartInput}
              onLoadMessageContext={
                typeof api.getMessageContext === 'function' &&
                app.activeConversationId
                  ? (messageId) =>
                      app.getMessageContext(app.activeConversationId!, messageId)
                  : undefined
              }
              pendingImages={app.pendingImages}
              onAddImages={(files) => {
                void app.addImages(files);
              }}
              onRemoveImage={app.removePendingImage}
              imageError={app.imageError}
              imageHint={app.imageHint}
              imageBusy={app.isPreparingImages}
              documentMentions={composerDocumentMentions}
              onUploadDocument={handleComposerUpload}
              uploadBusy={app.isUploadingDocuments}
              uploadError={app.composerUploadError}
            />
          ) : (
            <ChatLanding
              mode={app.mode}
              canChat={app.canChat}
              unavailableReason={app.chatUnavailableReason}
              isStreaming={app.isStreaming}
              isStarting={app.isStarting}
              chatError={app.chatError}
              routing={chatRouting}
              voice={voiceProps}
              toolsEnabled={app.toolsEnabled}
              onToggleTools={app.toggleToolsEnabled}
              toolApprovals={[]}
              approvalBusyId={app.approvalBusyId}
              approvalActionError={app.approvalActionError}
              onApproveApproval={(approvalId) => {
                void app.resolveToolApproval(approvalId, 'approve');
              }}
              onRejectApproval={(approvalId) => {
                void app.resolveToolApproval(approvalId, 'reject');
              }}
              onExecuteApproval={(approvalId) => {
                void app.resolveToolApproval(approvalId, 'execute');
              }}
              onExpireApproval={(approvalId) => {
                void app.expireToolApproval(approvalId);
              }}
              focusSignal={app.focusComposerNonce}
              draft={app.composerDraft}
              onDraftChange={app.updateComposerDraft}
              onSend={(content) => {
                void app.sendMessage(content);
              }}
              onStop={app.stopGeneration}
              onRetryChat={app.retryChatMessage}
              onReloadChat={app.reloadActiveConversation}
              onDismissChatError={app.dismissChatError}
              onNavigate={navigateSmartInput}
              pendingImages={app.pendingImages}
              onAddImages={(files) => {
                void app.addImages(files);
              }}
              onRemoveImage={app.removePendingImage}
              imageError={app.imageError}
              imageHint={app.imageHint}
              imageBusy={app.isPreparingImages}
              documentMentions={composerDocumentMentions}
              onUploadDocument={handleComposerUpload}
              uploadBusy={app.isUploadingDocuments}
              uploadError={app.composerUploadError}
            />
          )}
          </Suspense>
        </main>

        <MobileTabBar
          activeView={app.activeView}
          onShowToday={app.showToday}
          onShowChat={app.showChat}
          onShowSearch={app.showSearch}
          onShowTasks={app.showTasks}
          onShowResearch={app.showResearch}
          onShowFiles={app.showFiles}
          onShowGoogle={app.showGoogle}
          onShowWorkspace={app.showWorkspace}
          onShowMemory={app.showMemory}
          onShowIntelligence={app.showIntelligence}
          onShowSystem={app.showSystem}
          onShowPermissions={app.showPermissions}
          onShowSettings={app.showSettings}
        />

        <div className="sr-only" role="status" aria-live="polite" aria-atomic="true">
          {app.announcement}
        </div>
      </div>

      <ActivityToast
        entry={app.activityToast}
        busy={app.isUndoingActivity}
        error={app.activityActionError}
        onUndo={() => {
          void app.undoActivity();
        }}
        onDismiss={app.dismissActivityToast}
      />

      {app.notificationsSupported && (
        <NotificationPanel
          open={app.notificationsOpen}
          notifications={app.notifications}
          status={app.notificationsStatus}
          error={app.notificationsError}
          unreadCount={app.unreadCount}
          busyId={app.notificationBusyId}
          isMarkingAll={app.isMarkingAllNotificationsRead}
          actionError={app.notificationActionError}
          onClose={app.closeNotifications}
          onRefresh={app.refreshNotifications}
          onMarkRead={app.markNotificationRead}
          onDismiss={app.dismissNotification}
          onMarkAllRead={app.markAllNotificationsRead}
          onAction={app.handleNotificationAction}
        />
      )}

      {paletteOpen && (
      <CommandPalette
        open
        onClose={() => setPaletteOpen(false)}
        activeView={app.activeView}
        conversations={app.conversations}
        theme={themePreference}
        checklist={app.checklist}
        onChecklistAction={(item) => {
          void app.runChecklistAction(item);
        }}
        onNavigate={(view) => {
          switch (view) {
            case 'today':
              app.showToday();
              break;
            case 'chat':
              app.showChat();
              break;
            case 'search':
              app.showSearch();
              break;
            case 'tasks':
              app.showTasks();
              break;
            case 'research':
              app.showResearch();
              break;
            case 'files':
              app.showFiles();
              break;
            case 'google':
              app.showGoogle();
              break;
            case 'workspace':
              app.showWorkspace();
              break;
            case 'memory':
              app.showMemory();
              break;
            case 'intelligence':
              app.showIntelligence();
              break;
            case 'system':
              app.showSystem();
              break;
            case 'permissions':
              app.showPermissions();
              break;
            case 'settings':
              app.showSettings();
              break;
          }
        }}
        onSelectConversation={app.selectConversation}
        onNewConversation={app.startNewConversation}
        onSetTheme={setTheme}
        onOpenStyleguide={styleguideEnabled ? () => setStyleguideOpen(true) : undefined}
      />
      )}
    </div>
  );
}
