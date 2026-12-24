import type { ConnectionStatus } from '../hooks/useAthenaApp';
import type {
  Conversation,
  DashboardMode,
  IntelligenceResponse,
  ReadyResponse,
} from '../api/types';
import type { ResolvedTheme } from '../hooks/useTheme';
import { modelShortLabel } from '../lib/routing';
import { MoonIcon, SunIcon } from './Icons';

export function StatusPill({
  status,
  mode,
}: {
  status: ConnectionStatus;
  mode: DashboardMode;
}) {
  const label =
    mode === 'demo'
      ? 'Demo'
      : status === 'online'
        ? 'Online'
        : status === 'offline'
          ? 'Offline'
          : 'Checking';
  const tone = mode === 'demo' ? 'demo' : status;

  return (
    <span className={`status-pill status-pill--${tone}`} role="status" aria-live="polite">
      <span className={`status-dot status-dot--${tone}`} aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}

function providerDescription(
  mode: DashboardMode,
  readiness: ReadyResponse | null,
): { text: string; configured: boolean; title: string } | null {
  if (!readiness) {
    return null;
  }
  const provider = readiness.checks.llm_provider;
  return {
    text: `${provider.provider} / ${provider.model}`,
    configured: provider.configured,
    title:
      mode === 'demo'
        ? 'Demo adapter values (no live provider connected)'
        : provider.configured
          ? 'Active provider and model reported by the backend'
          : 'Provider reported by the backend, but it is not configured',
  };
}

export function ProviderBadge({
  mode,
  status,
  readiness,
}: {
  mode: DashboardMode;
  status: ConnectionStatus;
  readiness: ReadyResponse | null;
}) {
  const description = providerDescription(mode, readiness);

  if (!description) {
    const label =
      status === 'offline'
        ? 'Provider unavailable'
        : mode === 'demo'
          ? 'Demo adapter'
          : 'Checking provider…';
    return (
      <span className="provider-badge provider-badge--muted" title="No provider data available">
        {label}
      </span>
    );
  }

  return (
    <span
      className={`provider-badge ${description.configured ? '' : 'provider-badge--warning'}`}
      title={description.title}
    >
      <span className="provider-caption">Provider</span>
      <span className="provider-value">{description.text}</span>
      {!description.configured && <span className="provider-state">not configured</span>}
    </span>
  );
}

export function RoutingBadge({
  intelligence,
  activeConversation,
  temporaryModelKey,
}: {
  intelligence: IntelligenceResponse | null;
  activeConversation: Conversation | null;
  temporaryModelKey: string | null;
}) {
  if (!intelligence) {
    return null;
  }
  const models = intelligence.registry.models;
  const temporaryLabel = modelShortLabel(models, temporaryModelKey);
  if (temporaryLabel) {
    return (
      <span
        className="routing-badge routing-badge--override"
        title="Temporary override for the next message only; it reverts after sending"
      >
        <span className="routing-badge-caption">Routing</span>
        <span className="routing-badge-value">This message: {temporaryLabel}</span>
      </span>
    );
  }
  const conversationLabel = modelShortLabel(
    models,
    activeConversation?.override_model_key,
  );
  if (conversationLabel) {
    return (
      <span
        className="routing-badge routing-badge--override"
        title="Conversation-scoped model override"
      >
        <span className="routing-badge-caption">Routing</span>
        <span className="routing-badge-value">Conversation: {conversationLabel}</span>
      </span>
    );
  }
  if (intelligence.mode.mode === 'manual') {
    const manualLabel =
      modelShortLabel(models, intelligence.mode.manual_model_key) ?? 'not selected';
    return (
      <span
        className="routing-badge routing-badge--manual"
        title="Manual routing sends every request to the selected model"
      >
        <span className="routing-badge-caption">Routing</span>
        <span className="routing-badge-value">Manual: {manualLabel}</span>
      </span>
    );
  }
  return (
    <span
      className="routing-badge routing-badge--auto"
      title="Auto routing selects an eligible model by task, priority and health with ordered fallback"
    >
      <span className="routing-badge-caption">Routing</span>
      <span className="routing-badge-value">Auto</span>
    </span>
  );
}

export function ThemeToggle({
  theme,
  onToggle,
}: {
  theme: ResolvedTheme;
  onToggle: () => void;
}) {
  const label = theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme';
  return (
    <button
      type="button"
      className="icon-button"
      onClick={onToggle}
      aria-label={label}
      title={label}
    >
      {theme === 'dark' ? <SunIcon size={18} /> : <MoonIcon size={18} />}
    </button>
  );
}
