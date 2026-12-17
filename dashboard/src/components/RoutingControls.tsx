import { useId } from 'react';
import type { Conversation, IntelligenceResponse, TaskCategory } from '../api/types';
import type { LoadStatus } from '../hooks/useAthenaApp';
import {
  formatAvailabilityReason,
  formatTaskCategory,
  modelLabelFromIntelligence,
} from '../lib/routing';
import { SparkIcon } from './Icons';

export interface RoutingControlsProps {
  intelligence: IntelligenceResponse | null;
  intelligenceStatus: LoadStatus;
  intelligenceError: string | null;
  selectedTaskCategory: TaskCategory;
  onSelectTaskCategory: (category: TaskCategory) => void;
  temporaryModelKey: string | null;
  onSelectTemporaryModel: (modelKey: string | null) => void;
  activeConversation: Conversation | null;
  isUpdatingConversationOverride: boolean;
  overrideError: string | null;
  onSetConversationOverride: (modelKey: string | null) => void;
  onOpenIntelligence: () => void;
  isBusy: boolean;
}

interface RoutingControlsComponentProps extends RoutingControlsProps {
  variant: 'landing' | 'thread';
}

function ModelOptions({
  intelligence,
  temporaryModelKey,
  selectedKey,
}: {
  intelligence: IntelligenceResponse;
  temporaryModelKey: string | null;
  selectedKey?: string | null;
}) {
  return (
    <>
      {intelligence.registry.models.map((model) => {
        const isSelected = model.key === selectedKey || model.key === temporaryModelKey;
        const disabled = !model.available && !isSelected;
        return (
          <option key={model.key} value={model.key} disabled={disabled}>
            {model.label} — {model.provider} / {model.model_id}
            {!model.available
              ? ` (unavailable: ${formatAvailabilityReason(model.availability_reason)})`
              : ''}
          </option>
        );
      })}
    </>
  );
}

export function RoutingControls({
  variant,
  intelligence,
  intelligenceStatus,
  intelligenceError,
  selectedTaskCategory,
  onSelectTaskCategory,
  temporaryModelKey,
  onSelectTemporaryModel,
  activeConversation,
  isUpdatingConversationOverride,
  overrideError,
  onSetConversationOverride,
  onOpenIntelligence,
  isBusy,
}: RoutingControlsComponentProps) {
  const taskSelectId = useId();
  const tempSelectId = useId();
  const conversationSelectId = useId();

  const models = intelligence?.registry.models ?? [];
  const taskCategories = intelligence?.task_categories ?? [];
  const mode = intelligence?.mode ?? null;
  const availableModels = models.filter((model) => model.available);
  const hasAnyAvailableModel = availableModels.length > 0;

  let modeSummary = 'Loading routing configuration…';
  if (!intelligence && intelligenceStatus === 'error') {
    modeSummary = 'Routing configuration unavailable.';
  } else if (mode?.mode === 'manual') {
    const label = modelLabelFromIntelligence(models, mode.manual_model_key) ?? 'not selected';
    modeSummary = `Manual routing: every request uses ${label}.`;
  } else if (mode) {
    modeSummary =
      'Auto routing: ATHENA chooses an eligible model by task, priority and health, with ordered fallback.';
  }

  const tempOverrideLabel = modelLabelFromIntelligence(models, temporaryModelKey);
  const conversationOverrideLabel = modelLabelFromIntelligence(
    models,
    activeConversation?.override_model_key,
  );
  const controlsDisabled = !intelligence || isBusy;

  return (
    <div
      className={`routing-controls routing-controls--${variant}`}
      aria-label="Model routing controls"
    >
      <div className="routing-controls-row">
        <div className="routing-field">
          <label htmlFor={taskSelectId}>Task type</label>
          <select
            id={taskSelectId}
            value={selectedTaskCategory}
            onChange={(event) => onSelectTaskCategory(event.target.value as TaskCategory)}
            disabled={controlsDisabled}
          >
            {taskCategories.length === 0 ? (
              <option value={selectedTaskCategory}>
                {formatTaskCategory(selectedTaskCategory)}
              </option>
            ) : (
              taskCategories.map((category) => (
                <option key={category} value={category}>
                  {formatTaskCategory(category)}
                </option>
              ))
            )}
          </select>
        </div>

        <div className="routing-field">
          <label htmlFor={tempSelectId}>This message only</label>
          <select
            id={tempSelectId}
            value={temporaryModelKey ?? ''}
            onChange={(event) => onSelectTemporaryModel(event.target.value || null)}
            disabled={controlsDisabled}
          >
            <option value="">Use active route</option>
            {intelligence && (
              <ModelOptions
                intelligence={intelligence}
                temporaryModelKey={temporaryModelKey}
              />
            )}
          </select>
        </div>

        {activeConversation && (
          <div className="routing-field">
            <label htmlFor={conversationSelectId}>This conversation</label>
            <select
              id={conversationSelectId}
              value={activeConversation.override_model_key ?? ''}
              onChange={(event) => onSetConversationOverride(event.target.value || null)}
              disabled={controlsDisabled || isUpdatingConversationOverride}
            >
              <option value="">Use global mode</option>
              {intelligence && (
                <ModelOptions
                  intelligence={intelligence}
                  temporaryModelKey={null}
                  selectedKey={activeConversation.override_model_key ?? null}
                />
              )}
            </select>
          </div>
        )}

        <button
          type="button"
          className="routing-manage-button"
          onClick={onOpenIntelligence}
        >
          <SparkIcon size={14} />
          <span>Manage models</span>
        </button>
      </div>

      <p className="routing-summary">
        <span>{modeSummary}</span>
        {tempOverrideLabel && (
          <span className="routing-summary-override">
            This message only: {tempOverrideLabel}. Reverts after sending.
          </span>
        )}
        {conversationOverrideLabel && (
          <span className="routing-summary-override">
            This conversation: {conversationOverrideLabel}.
          </span>
        )}
      </p>

      {intelligenceStatus === 'error' && !intelligence && (
        <p className="routing-warning" role="status">
          {intelligenceError ?? 'The model registry could not be loaded.'} Routing controls are
          unavailable until it loads.
        </p>
      )}

      {intelligence && intelligenceStatus === 'error' && intelligenceError && (
        <p className="routing-warning" role="status">
          Could not refresh routing data: {intelligenceError}
        </p>
      )}

      {intelligence && !hasAnyAvailableModel && (
        <p className="routing-warning" role="status">
          No enabled, configured model is currently available. Check the registry, provider
          credentials or cooldowns before sending.
        </p>
      )}

      {overrideError && (
        <p className="routing-warning" role="alert">
          {overrideError}
        </p>
      )}
    </div>
  );
}
