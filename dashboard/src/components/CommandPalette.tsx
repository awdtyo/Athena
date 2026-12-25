import { useEffect, useId, useMemo, useRef, useState } from 'react';
import type { KeyboardEvent as ReactKeyboardEvent, ReactNode } from 'react';
import type {
  Conversation,
  SetupChecklist,
  SetupChecklistItem,
} from '../api/types';
import type { DashboardView } from '../hooks/useAthenaApp';
import type { Theme } from '../hooks/useTheme';
import {
  ConversationIcon,
  FilesIcon,
  GoogleIcon,
  HomeIcon,
  InfoIcon,
  MemoryIcon,
  MoonIcon,
  PlusIcon,
  ResearchIcon,
  SearchIcon,
  SettingsIcon,
  ShieldIcon,
  SparkIcon,
  SunIcon,
  SystemIcon,
  TaskIcon,
} from './Icons';

interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
  activeView: DashboardView;
  conversations: Conversation[];
  theme: Theme;
  checklist?: SetupChecklist | null;
  onChecklistAction?: (item: SetupChecklistItem) => void;
  onNavigate: (view: DashboardView) => void;
  onSelectConversation: (conversationId: string) => void;
  onNewConversation: () => void;
  onSetTheme: (theme: Theme) => void;
  onOpenStyleguide?: () => void;
}

interface CommandItem {
  id: string;
  group: string;
  label: string;
  hint?: string;
  keywords?: string;
  icon: ReactNode;
  run: () => void;
}

const PAGE_COMMANDS: Array<{
  view: DashboardView;
  label: string;
  hint: string;
  keywords: string;
  icon: ReactNode;
}> = [
  { view: 'today', label: 'Today', hint: 'Daily overview', keywords: 'home briefing dashboard summary', icon: <HomeIcon size={16} /> },
  { view: 'chat', label: 'Chat', hint: 'Conversation', keywords: 'talk message', icon: <ConversationIcon size={16} /> },
  { view: 'search', label: 'Search chats', hint: 'Past conversations', keywords: 'find history messages transcripts', icon: <SearchIcon size={16} /> },
  { view: 'workspace', label: 'Workspace', hint: 'Spaces, capture and briefings', keywords: 'space inbox capture briefings project', icon: <FilesIcon size={16} /> },
  { view: 'tasks', label: 'Tasks', hint: 'Reminders and briefings', keywords: 'todo reminder briefing', icon: <TaskIcon size={16} /> },
  { view: 'research', label: 'Research', hint: 'Sources and synthesis', keywords: 'search web sources', icon: <ResearchIcon size={16} /> },
  { view: 'files', label: 'Files', hint: 'Documents', keywords: 'documents folder', icon: <FilesIcon size={16} /> },
  { view: 'google', label: 'Google', hint: 'Integrations', keywords: 'gmail calendar drive', icon: <GoogleIcon size={16} /> },
  { view: 'memory', label: 'Memory', hint: 'Long-term memory', keywords: 'remember notes', icon: <MemoryIcon size={16} /> },
  { view: 'intelligence', label: 'Intelligence', hint: 'Models and routing', keywords: 'model provider routing', icon: <SparkIcon size={16} /> },
  { view: 'permissions', label: 'Permissions', hint: 'Trust and connections', keywords: 'trust tools connections access secrets providers', icon: <ShieldIcon size={16} /> },
  { view: 'settings', label: 'Settings', hint: 'Preferences, devices and maintenance', keywords: 'preferences devices compact default view style notes checklist cache provider test maintenance', icon: <SettingsIcon size={16} /> },
  { view: 'system', label: 'System', hint: 'Monitoring', keywords: 'status health host', icon: <SystemIcon size={16} /> },
];

export function CommandPalette({
  open,
  onClose,
  activeView,
  conversations,
  theme,
  checklist,
  onChecklistAction,
  onNavigate,
  onSelectConversation,
  onNewConversation,
  onSetTheme,
  onOpenStyleguide,
}: CommandPaletteProps) {
  const [query, setQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const dialogRef = useRef<HTMLDivElement>(null);
  const baseId = useId();
  const listId = `${baseId}-list`;

  useEffect(() => {
    if (!open) {
      return;
    }
    const previous = document.activeElement as HTMLElement | null;
    const timer = window.setTimeout(() => inputRef.current?.focus(), 0);
    return () => {
      window.clearTimeout(timer);
      previous?.focus?.();
    };
  }, [open]);

  const items = useMemo<CommandItem[]>(() => {
    const needle = query.trim().toLowerCase();
    const matches = (...fields: Array<string | undefined>) =>
      !needle || fields.some((field) => (field ?? '').toLowerCase().includes(needle));

    const list: CommandItem[] = [];

    if (checklist && onChecklistAction) {
      const setupCommands: Array<{
        itemId: string;
        label: string;
        hint: string;
        keywords: string;
        icon: ReactNode;
      }> = [
        {
          itemId: 'provider',
          label: 'Setup: Test model',
          hint: 'Check the configured provider responds',
          keywords: 'setup onboarding provider model test',
          icon: <SparkIcon size={16} />,
        },
        {
          itemId: 'timezone',
          label: 'Setup: Confirm timezone',
          hint: 'Confirm briefing and reminder timezone',
          keywords: 'setup onboarding timezone confirm local time',
          icon: <SettingsIcon size={16} />,
        },
        {
          itemId: 'google',
          label: 'Setup: Connect Google',
          hint: 'Connect read-only Google services',
          keywords: 'setup onboarding google connect integrations',
          icon: <GoogleIcon size={16} />,
        },
        {
          itemId: 'first_action',
          label: 'Setup: Create first task',
          hint: 'Add a task, reminder or memory',
          keywords: 'setup onboarding first task reminder memory',
          icon: <TaskIcon size={16} />,
        },
      ];
      for (const command of setupCommands) {
        const item = checklist.items.find(
          (candidate) => candidate.id === command.itemId,
        );
        if (!item || item.complete) continue;
        if (!matches(command.label, command.hint, command.keywords)) continue;
        list.push({
          id: `setup:${item.id}`,
          group: 'Setup',
          label: command.label,
          hint: command.hint,
          keywords: command.keywords,
          icon: command.icon,
          run: () => {
            onChecklistAction(item);
            onClose();
          },
        });
      }
    }

    if (matches('New conversation', 'Start fresh', 'new chat create')) {
      list.push({
        id: 'action:new-chat',
        group: 'Actions',
        label: 'New conversation',
        hint: 'Start fresh',
        keywords: 'new chat create',
        icon: <PlusIcon size={16} />,
        run: () => {
          onNewConversation();
          onClose();
        },
      });
    }
    for (const page of PAGE_COMMANDS) {
      if (!matches(page.label, page.hint, page.keywords)) continue;
      list.push({
        id: `page:${page.view}`,
        group: 'Pages',
        label: page.label,
        hint: page.view === activeView ? 'Current page' : page.hint,
        keywords: page.keywords,
        icon: page.icon,
        run: () => {
          onNavigate(page.view);
          onClose();
        },
      });
    }
    if (onOpenStyleguide && matches('Styleguide', 'Design system', 'design tokens components ui')) {
      list.push({
        id: 'page:styleguide',
        group: 'Pages',
        label: 'Styleguide',
        hint: 'Design system (dev / demo)',
        keywords: 'design tokens components ui',
        icon: <InfoIcon size={16} />,
        run: () => {
          onOpenStyleguide();
          onClose();
        },
      });
    }
    const themes: Array<{ value: Theme; label: string; hint: string; icon: ReactNode }> = [
      { value: 'dark', label: 'Theme: Dark', hint: 'Calm midnight', icon: <MoonIcon size={16} /> },
      { value: 'light', label: 'Theme: Light', hint: 'Warm paper', icon: <SunIcon size={16} /> },
      { value: 'auto', label: 'Theme: Auto', hint: 'Follow system', icon: <HomeIcon size={16} /> },
    ];
    for (const option of themes) {
      if (!matches(option.label, option.hint, 'theme appearance color')) continue;
      list.push({
        id: `theme:${option.value}`,
        group: 'Theme',
        label: option.label,
        hint: theme === option.value ? 'Active' : option.hint,
        keywords: 'theme appearance',
        icon: option.icon,
        run: () => {
          onSetTheme(option.value);
          onClose();
        },
      });
    }
    const matchingConversations = conversations
      .filter((conversation) => matches(conversation.title))
      .slice(0, needle ? 8 : 4);
    for (const conversation of matchingConversations) {
      list.push({
        id: `conversation:${conversation.id}`,
        group: 'Conversations',
        label: conversation.title,
        hint: 'Open conversation',
        icon: <ConversationIcon size={16} />,
        run: () => {
          onSelectConversation(conversation.id);
          onClose();
        },
      });
    }
    return list;
  }, [
    query,
    theme,
    activeView,
    conversations,
    checklist,
    onChecklistAction,
    onNavigate,
    onSelectConversation,
    onNewConversation,
    onSetTheme,
    onOpenStyleguide,
    onClose,
  ]);

  if (!open) {
    return null;
  }

  const safeIndex = Math.min(activeIndex, Math.max(items.length - 1, 0));

  const runItem = (item: CommandItem | undefined) => {
    if (!item) return;
    item.run();
  };

  const handleKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Escape') {
      event.preventDefault();
      onClose();
      return;
    }
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      setActiveIndex((index) => (items.length ? (index + 1) % items.length : 0));
      return;
    }
    if (event.key === 'ArrowUp') {
      event.preventDefault();
      setActiveIndex((index) => (items.length ? (index - 1 + items.length) % items.length : 0));
      return;
    }
    if (event.key === 'Home' && event.target === inputRef.current) {
      event.preventDefault();
      setActiveIndex(0);
      return;
    }
    if (event.key === 'End' && event.target === inputRef.current) {
      event.preventDefault();
      setActiveIndex(Math.max(items.length - 1, 0));
      return;
    }
    if (event.key === 'Enter') {
      event.preventDefault();
      runItem(items[safeIndex]);
      return;
    }
    if (event.key === 'Tab') {
      event.preventDefault();
      if (document.activeElement === inputRef.current) {
        closeRef.current?.focus();
      } else {
        inputRef.current?.focus();
      }
    }
  };

  const activeOptionId = items[safeIndex] ? `${baseId}-opt-${safeIndex}` : undefined;
  let lastGroup = '';
  const rendered: ReactNode[] = [];
  items.forEach((item, index) => {
    if (item.group !== lastGroup) {
      lastGroup = item.group;
      rendered.push(
        <div className="command-group-label" key={`group-${item.group}`} role="presentation">
          {item.group}
        </div>,
      );
    }
    rendered.push(
      <div
        key={item.id}
        id={`${baseId}-opt-${index}`}
        role="option"
        aria-selected={index === safeIndex}
        className={`command-option ${index === safeIndex ? 'is-active' : ''}`}
        onMouseEnter={() => setActiveIndex(index)}
        onMouseMove={() => setActiveIndex(index)}
        onClick={() => runItem(item)}
      >
        <span className="command-option-icon" aria-hidden="true">
          {item.icon}
        </span>
        <span className="command-option-copy">
          <span className="command-option-label">{item.label}</span>
          {item.hint && <span className="command-option-hint">{item.hint}</span>}
        </span>
        <kbd className="command-option-key">↵</kbd>
      </div>,
    );
  });

  return (
    <div
      className="command-overlay"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        ref={dialogRef}
        className="command-palette"
        role="dialog"
        aria-modal="true"
        aria-label="Command palette"
        data-command-palette="true"
        onKeyDown={handleKeyDown}
      >
        <div className="command-input-row">
          <SearchIcon size={17} />
          <input
            ref={inputRef}
            className="command-input"
            type="text"
            role="combobox"
            aria-expanded="true"
            aria-controls={listId}
            aria-activedescendant={activeOptionId}
            aria-autocomplete="list"
            aria-label="Search pages, actions and conversations"
            placeholder="Jump to a page, start a chat, switch theme…"
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setActiveIndex(0);
            }}
          />
          <button
            ref={closeRef}
            type="button"
            className="command-close"
            onClick={onClose}
            aria-label="Close command palette"
            title="Close (Esc)"
          >
            Esc
          </button>
        </div>
        <div
          id={listId}
          className="command-list"
          role="listbox"
          aria-label="Commands"
        >
          {rendered.length > 0 ? (
            rendered
          ) : (
            <p className="command-empty">Nothing matches “{query}”.</p>
          )}
        </div>
        <footer className="command-footer" aria-hidden="true">
          <span><kbd>↑</kbd><kbd>↓</kbd> navigate</span>
          <span><kbd>↵</kbd> open</span>
          <span><kbd>Esc</kbd> close</span>
        </footer>
      </div>
    </div>
  );
}
