import type {
  Conversation,
  DashboardMode,
  IntelligenceResponse,
  ReadyResponse,
} from '../api/types';
import type { ConnectionStatus } from '../hooks/useAthenaApp';
import type { ResolvedTheme } from '../hooks/useTheme';
import { MenuIcon, SearchIcon } from './Icons';
import {
  ProviderBadge,
  RoutingBadge,
  StatusPill,
  ThemeToggle,
} from './Status';

interface TopbarProps {
  title: string;
  eyebrow: string;
  isConversation: boolean;
  mode: DashboardMode;
  connectionStatus: ConnectionStatus;
  readiness: ReadyResponse | null;
  intelligence: IntelligenceResponse | null;
  activeConversation: Conversation | null;
  temporaryModelKey: string | null;
  sidebarOpen: boolean;
  theme: ResolvedTheme;
  onOpenSidebar: () => void;
  onOpenPalette: () => void;
  onToggleTheme: () => void;
}

export function Topbar({
  title,
  eyebrow,
  isConversation,
  mode,
  connectionStatus,
  readiness,
  intelligence,
  activeConversation,
  temporaryModelKey,
  sidebarOpen,
  theme,
  onOpenSidebar,
  onOpenPalette,
  onToggleTheme,
}: TopbarProps) {
  return (
    <header className="topbar">
      <div className="topbar-main">
        <button
          type="button"
          className="icon-button topbar-menu"
          onClick={onOpenSidebar}
          aria-label="Open conversations"
          aria-controls="conversation-sidebar"
          aria-expanded={sidebarOpen}
          title="Open conversations"
        >
          <MenuIcon size={19} />
        </button>
        <div className="topbar-title">
          <span className="topbar-eyebrow">{eyebrow}</span>
          {isConversation ? (
            <h1 id="main-title" title={title}>
              {title}
            </h1>
          ) : (
            <span id="main-title" className="topbar-title-text" title={title}>
              {title}
            </span>
          )}
        </div>
      </div>
      <div className="topbar-meta">
        <RoutingBadge
          intelligence={intelligence}
          activeConversation={activeConversation}
          temporaryModelKey={temporaryModelKey}
        />
        <ProviderBadge mode={mode} status={connectionStatus} readiness={readiness} />
        <div className="topbar-actions">
          <button
            type="button"
            className="icon-button topbar-search"
            onClick={onOpenPalette}
            aria-label="Open command palette"
            title="Command palette (Ctrl K)"
          >
            <SearchIcon size={17} />
          </button>
          <StatusPill status={connectionStatus} mode={mode} />
          <ThemeToggle theme={theme} onToggle={onToggleTheme} />
        </div>
      </div>
    </header>
  );
}
