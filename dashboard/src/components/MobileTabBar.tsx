import { useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import type { DashboardView } from '../hooks/useAthenaApp';
import {
  CloseIcon,
  ConversationIcon,
  FilesIcon,
  GoogleIcon,
  HomeIcon,
  MemoryIcon,
  MoreIcon,
  ResearchIcon,
  SearchIcon,
  SettingsIcon,
  ShieldIcon,
  SparkIcon,
  SystemIcon,
  TaskIcon,
} from './Icons';

interface MobileTabBarProps {
  activeView: DashboardView;
  onShowToday: () => void;
  onShowChat: () => void;
  onShowSearch: () => void;
  onShowTasks: () => void;
  onShowResearch: () => void;
  onShowFiles: () => void;
  onShowGoogle: () => void;
  onShowWorkspace: () => void;
  onShowMemory: () => void;
  onShowIntelligence: () => void;
  onShowSystem: () => void;
  onShowPermissions: () => void;
  onShowSettings: () => void;
}

interface TabButtonProps {
  label: string;
  active: boolean;
  onClick: () => void;
  children: ReactNode;
}

function TabButton({ label, active, onClick, children }: TabButtonProps) {
  return (
    <button
      type="button"
      className={`mobile-tab ${active ? 'is-active' : ''}`}
      onClick={onClick}
      aria-current={active ? 'page' : undefined}
    >
      <span className="mobile-tab-icon" aria-hidden="true">
        {children}
      </span>
      <span className="mobile-tab-label">{label}</span>
    </button>
  );
}

const MORE_ITEMS: Array<{
  view: DashboardView;
  label: string;
  hint: string;
  icon: ReactNode;
}> = [
  { view: 'search', label: 'Search chats', hint: 'Past conversations', icon: <SearchIcon size={19} /> },
  { view: 'files', label: 'Files', hint: 'Documents', icon: <FilesIcon size={19} /> },
  { view: 'google', label: 'Google', hint: 'Integrations', icon: <GoogleIcon size={19} /> },
  { view: 'workspace', label: 'Workspace', hint: 'Spaces and capture', icon: <FilesIcon size={19} /> },
  { view: 'memory', label: 'Memory', hint: 'Long-term memory', icon: <MemoryIcon size={19} /> },
  { view: 'intelligence', label: 'Intelligence', hint: 'Models and routing', icon: <SparkIcon size={19} /> },
  { view: 'permissions', label: 'Permissions', hint: 'Trust and connections', icon: <ShieldIcon size={19} /> },
  { view: 'settings', label: 'Settings', hint: 'Preferences and maintenance', icon: <SettingsIcon size={19} /> },
  { view: 'system', label: 'System', hint: 'Monitoring', icon: <SystemIcon size={19} /> },
];

export function MobileTabBar({
  activeView,
  onShowToday,
  onShowChat,
  onShowSearch,
  onShowTasks,
  onShowResearch,
  onShowFiles,
  onShowGoogle,
  onShowWorkspace,
  onShowMemory,
  onShowIntelligence,
  onShowSystem,
  onShowPermissions,
  onShowSettings,
}: MobileTabBarProps) {
  const [moreOpen, setMoreOpen] = useState(false);
  const closeRef = useRef<HTMLButtonElement>(null);
  const sheetRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!moreOpen) return;
    const previous = document.activeElement as HTMLElement | null;
    const timer = window.setTimeout(() => closeRef.current?.focus(), 0);
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setMoreOpen(false);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener('keydown', onKeyDown);
      previous?.focus?.();
    };
  }, [moreOpen]);

  const handleShow = (view: DashboardView) => {
    setMoreOpen(false);
    switch (view) {
      case 'search':
        onShowSearch();
        break;
      case 'files':
        onShowFiles();
        break;
      case 'google':
        onShowGoogle();
        break;
      case 'workspace':
        onShowWorkspace();
        break;
      case 'memory':
        onShowMemory();
        break;
      case 'intelligence':
        onShowIntelligence();
        break;
      case 'permissions':
        onShowPermissions();
        break;
      case 'settings':
        onShowSettings();
        break;
      case 'system':
        onShowSystem();
        break;
      default:
        break;
    }
  };

  const moreActive = MORE_ITEMS.some((item) => item.view === activeView);

  return (
    <>
      <nav className="mobile-tabbar" aria-label="Primary">
        <TabButton label="Today" active={activeView === 'today'} onClick={onShowToday}>
          <HomeIcon size={20} />
        </TabButton>
        <TabButton label="Chat" active={activeView === 'chat'} onClick={onShowChat}>
          <ConversationIcon size={20} />
        </TabButton>
        <TabButton label="Tasks" active={activeView === 'tasks'} onClick={onShowTasks}>
          <TaskIcon size={20} />
        </TabButton>
        <TabButton label="Research" active={activeView === 'research'} onClick={onShowResearch}>
          <ResearchIcon size={20} />
        </TabButton>
        <TabButton label="More" active={moreActive || moreOpen} onClick={() => setMoreOpen(true)}>
          <MoreIcon size={20} />
        </TabButton>
      </nav>

      {moreOpen && (
        <div
          className="mobile-sheet-overlay"
          role="presentation"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) setMoreOpen(false);
          }}
        >
          <div
            ref={sheetRef}
            className="mobile-more-sheet"
            role="dialog"
            aria-modal="true"
            aria-label="More pages"
            onKeyDown={(event) => {
              if (event.key !== 'Tab') return;
              const focusables = sheetRef.current?.querySelectorAll<HTMLElement>(
                'button:not([disabled])',
              );
              if (!focusables || focusables.length === 0) return;
              const first = focusables[0];
              const last = focusables[focusables.length - 1];
              if (event.shiftKey && document.activeElement === first) {
                event.preventDefault();
                last.focus();
              } else if (!event.shiftKey && document.activeElement === last) {
                event.preventDefault();
                first.focus();
              }
            }}
          >
            <div className="mobile-sheet-head">
              <span className="mobile-sheet-title">More</span>
              <button
                ref={closeRef}
                type="button"
                className="icon-button"
                onClick={() => setMoreOpen(false)}
                aria-label="Close more pages"
              >
                <CloseIcon size={18} />
              </button>
            </div>
            <div className="mobile-sheet-grid">
              {MORE_ITEMS.map((item) => (
                <button
                  key={item.view}
                  type="button"
                  className={`mobile-sheet-item ${activeView === item.view ? 'is-active' : ''}`}
                  onClick={() => handleShow(item.view)}
                  aria-current={activeView === item.view ? 'page' : undefined}
                >
                  <span className="mobile-sheet-icon" aria-hidden="true">
                    {item.icon}
                  </span>
                  <span className="mobile-sheet-copy">
                    <strong>{item.label}</strong>
                    <span>{item.hint}</span>
                  </span>
                </button>
              ))}
            </div>
          </div>
        </div>
      )}
    </>
  );
}
