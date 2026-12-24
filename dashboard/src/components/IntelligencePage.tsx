import { useId, useState } from 'react';
import type {
  CustomProviderConnectionCreateInput,
  CustomProviderConnectionUpdateInput,
  CustomProviderFetchModelsInput,
  CustomProviderFetchModelsResponse,
  CustomProviderInfo,
  CustomProviderModelUpdateInput,
  CustomProviderModelsAddInput,
  IntelligenceResponse,
  ModelInfo,
  RoutingMode,
  ToolPolicy,
} from '../api/types';
import type { LoadStatus, ModelTestState } from '../hooks/useAthenaApp';
import {
  formatAvailabilityReason,
  formatCapability,
  formatHealthStatus,
  formatTaskCategory,
  quotaLabel,
} from '../lib/routing';
import { fullTimestamp } from '../lib/time';
import { CustomProviderSection } from './CustomProviderSection';
import { InlineError, NoticeBanner } from './Feedback';
import {
  AlertIcon,
  CloseIcon,
  RefreshIcon,
  ShieldIcon,
  SparkIcon,
} from './Icons';

interface IntelligencePageProps {
  intelligence: IntelligenceResponse | null;
  status: LoadStatus;
  error: string | null;
  errorCode: string | null;
  actionError: string | null;
  isUpdatingMode: boolean;
  isUpdatingTaskRoute: boolean;
  modelTestStates: Record<string, ModelTestState>;
  onRefresh: () => void;
  onSetMode: (mode: RoutingMode, manualModelKey: string | null) => Promise<boolean> | void;
  onSetTaskRoute: (category: string, modelKeys: string[]) => Promise<boolean> | void;
  onTestModel: (modelKey: string) => void;
  onClearActionError: () => void;
  toolPolicy: ToolPolicy | null;
  toolPolicyStatus: LoadStatus;
  toolPolicyError: string | null;
  onRefreshToolPolicy: () => void;
  customProvider: CustomProviderInfo | null;
  customProviderStatus: LoadStatus;
  customProviderError: string | null;
  isSavingCustomProvider: boolean;
  isFetchingCustomModels: boolean;
  onCreateCustomProviderConnection: (
    input: CustomProviderConnectionCreateInput,
  ) => Promise<boolean> | void;
  onUpdateCustomProviderConnection: (
    connectionId: string,
    input: CustomProviderConnectionUpdateInput,
  ) => Promise<boolean> | void;
  onRemoveCustomProviderConnection: (
    connectionId: string,
  ) => Promise<boolean> | void;
  onAddCustomProviderModels: (
    connectionId: string,
    input: CustomProviderModelsAddInput,
  ) => Promise<boolean> | void;
  onUpdateCustomProviderModel: (
    modelKey: string,
    input: CustomProviderModelUpdateInput,
  ) => Promise<boolean> | void;
  onRemoveCustomProviderModel: (modelKey: string) => Promise<boolean> | void;
  onFetchCustomProviderModels: (
    input: CustomProviderFetchModelsInput,
  ) => Promise<CustomProviderFetchModelsResponse | null> | void;
  onRefreshCustomProvider: () => void;
  onClearCustomProviderError: () => void;
}

function timestampLabel(value: string | null): string {
  if (!value) {
    return 'unknown';
  }
  return fullTimestamp(value) || 'unknown';
}

function ModelTestResultPanel({ state }: { state: ModelTestState }) {
  if (state.status === 'testing') {
    return (
      <div className="model-test-result" role="status">
        <span className="spinner spinner--small" aria-hidden="true" />
        <span>Testing model…</span>
      </div>
    );
  }
  if (state.result) {
    const result = state.result;
    return (
      <div
        className={`model-test-result ${
          result.ok ? 'model-test-result--success' : 'model-test-result--error'
        }`}
        role={result.ok ? 'status' : 'alert'}
      >
        <strong>{result.ok ? 'Test passed' : 'Test failed'}</strong>
        <span>{result.message}</span>
        <span className="model-test-meta">
          {result.latency_ms} ms · quota {quotaLabel(result.quota)}
          {result.code ? ` · ${result.code}` : ''}
        </span>
        {result.sample && (
          <span className="model-test-sample">Sample response: {result.sample}</span>
        )}
      </div>
    );
  }
  if (state.error) {
    return (
      <div className="model-test-result model-test-result--error" role="alert">
        <strong>Test request failed</strong>
        <span>{state.error}</span>
      </div>
    );
  }
  return null;
}

function ModelCard({
  model,
  providerLabel,
  testState,
  onTest,
}: {
  model: ModelInfo;
  providerLabel: string;
  testState: ModelTestState | undefined;
  onTest: () => void;
}) {
  const isTesting = testState?.status === 'testing';
  return (
    <article className="model-card" aria-label={`${model.label} model`}>
      <header className="model-card-head">
        <div className="model-card-title">
          <h3>{model.label}</h3>
          <p className="model-id">
            {providerLabel} · {model.provider} / {model.model_id}
          </p>
          <p className="model-key">Key: {model.key}</p>
        </div>
        <div className="badge-row">
          <span className={`badge ${model.available ? 'badge--ok' : 'badge--warning'}`}>
            {model.available ? 'Available' : 'Unavailable'}
          </span>
          <span className="badge">{model.enabled ? 'Enabled' : 'Disabled'}</span>
          <span className="badge">Billing: {model.billing}</span>
        </div>
      </header>

      <p className="model-description">{model.description}</p>

      {!model.available && (
        <p className="model-unavailable">
          Unavailable: {formatAvailabilityReason(model.availability_reason)}
        </p>
      )}

      <dl className="model-facts">
        <div>
          <dt>Priority</dt>
          <dd>{model.priority}</dd>
        </div>
        <div>
          <dt>Timeout</dt>
          <dd>{model.timeout_seconds}s</dd>
        </div>
        <div>
          <dt>Provider configured</dt>
          <dd>{model.configured ? 'yes' : 'no'}</dd>
        </div>
        <div>
          <dt>Health</dt>
          <dd>{formatHealthStatus(model.health.status)}</dd>
        </div>
        <div>
          <dt>Quota</dt>
          <dd>{quotaLabel(model.health.quota)}</dd>
        </div>
        <div>
          <dt>Last latency</dt>
          <dd>
            {model.health.last_latency_ms === null
              ? 'unknown'
              : `${model.health.last_latency_ms} ms`}
          </dd>
        </div>
        <div>
          <dt>Last success</dt>
          <dd>{timestampLabel(model.health.last_success_at)}</dd>
        </div>
        <div>
          <dt>Last failure</dt>
          <dd>{timestampLabel(model.health.last_failure_at)}</dd>
        </div>
        <div>
          <dt>Last error</dt>
          <dd>{model.health.last_error_code ?? 'none'}</dd>
        </div>
        <div>
          <dt>Cooldown until</dt>
          <dd>{timestampLabel(model.health.cooldown_until)}</dd>
        </div>
      </dl>

      <div className="chip-row">
        <span className="chip-row-label">Capabilities</span>
        {model.capabilities.map((capability) => (
          <span className="chip" key={capability}>
            {formatCapability(capability)}
          </span>
        ))}
      </div>
      <div className="chip-row">
        <span className="chip-row-label">Tasks</span>
        {model.tasks.map((task) => (
          <span className="chip" key={task}>
            {formatTaskCategory(task)}
          </span>
        ))}
      </div>

      {model.warnings.length > 0 && (
        <ul className="warning-list">
          {model.warnings.map((warning) => (
            <li key={warning}>{warning}</li>
          ))}
        </ul>
      )}

      <div className="model-test-row">
        <button
          type="button"
          className="button button--small"
          onClick={onTest}
          disabled={!model.available || isTesting}
        >
          {isTesting ? (
            <span className="spinner spinner--small" aria-hidden="true" />
          ) : (
            <ShieldIcon size={14} />
          )}
          {isTesting ? 'Testing…' : 'Test model'}
        </button>
        <span className="model-test-hint">
          {model.available
            ? 'Sends a small synthetic "OK" test prompt through the backend.'
            : 'Model tests are disabled for unavailable models.'}
        </span>
      </div>

      {testState && <ModelTestResultPanel state={testState} />}
    </article>
  );
}

export function IntelligencePage({
  intelligence,
  status,
  error,
  errorCode,
  actionError,
  isUpdatingMode,
  isUpdatingTaskRoute,
  modelTestStates,
  onRefresh,
  onSetMode,
  onSetTaskRoute,
  onTestModel,
  onClearActionError,
  toolPolicy,
  toolPolicyStatus,
  toolPolicyError,
  onRefreshToolPolicy,
  customProvider,
  customProviderStatus,
  customProviderError,
  isSavingCustomProvider,
  isFetchingCustomModels,
  onCreateCustomProviderConnection,
  onUpdateCustomProviderConnection,
  onRemoveCustomProviderConnection,
  onAddCustomProviderModels,
  onUpdateCustomProviderModel,
  onRemoveCustomProviderModel,
  onFetchCustomProviderModels,
  onRefreshCustomProvider,
  onClearCustomProviderError,
}: IntelligencePageProps) {
  const manualSelectId = useId();
  const [manualChoice, setManualChoice] = useState('');

  const models = intelligence?.registry.models ?? [];
  const providers = intelligence?.registry.providers ?? [];
  const availableModels = models.filter((model) => model.available);
  const modelByKey = new Map(models.map((model) => [model.key, model]));
  const providerByKey = new Map(providers.map((provider) => [provider.id, provider]));
  const mode = intelligence?.mode ?? null;

  const fallbackManualKey =
    mode?.manual_model_key &&
    availableModels.some((model) => model.key === mode.manual_model_key)
      ? mode.manual_model_key
      : '';
  const selectedManualKey = availableModels.some((model) => model.key === manualChoice)
    ? manualChoice
    : fallbackManualKey || (availableModels[0]?.key ?? '');
  const manualActive =
    mode?.mode === 'manual' && mode.manual_model_key === selectedManualKey;

  const moveRouteModel = (category: string, keys: string[], index: number, direction: -1 | 1) => {
    const target = index + direction;
    if (target < 0 || target >= keys.length) {
      return;
    }
    const next = [...keys];
    [next[index], next[target]] = [next[target], next[index]];
    void onSetTaskRoute(category, next);
  };

  return (
    <section className="intelligence-view" aria-labelledby="intelligence-heading">
      <div className="intelligence-inner">
        <header className="intelligence-header">
          <div>
            <p className="eyebrow">Model routing</p>
            <h1 id="intelligence-heading">Intelligence</h1>
            <p className="intelligence-lede">
              Inspect the model registry, choose how ATHENA routes requests, tune task-specific
              fallback order and check provider health. Quota is reported as{' '}
              <code>unknown</code> unless a provider exposes a reliable quota endpoint.
            </p>
          </div>
          <button
            type="button"
            className="button button--small"
            onClick={onRefresh}
            disabled={status === 'loading'}
          >
            <RefreshIcon size={14} />
            {status === 'loading' ? 'Refreshing…' : 'Refresh'}
          </button>
        </header>

        {actionError && (
          <div className="intel-action-error" role="alert">
            <AlertIcon size={17} />
            <p>{actionError}</p>
            <button
              type="button"
              className="icon-button icon-button--small"
              onClick={onClearActionError}
              aria-label="Dismiss routing error"
            >
              <CloseIcon size={15} />
            </button>
          </div>
        )}

        {status === 'loading' && !intelligence && (
          <div className="intelligence-loading" role="status" aria-label="Loading model registry">
            <span className="skeleton intelligence-skeleton" />
            <span className="skeleton intelligence-skeleton intelligence-skeleton--short" />
            <span className="skeleton intelligence-skeleton" />
          </div>
        )}

        {status === 'error' && !intelligence && (
          <div className="intelligence-error-state">
            {errorCode === 'model_registry_invalid' && (
              <NoticeBanner
                tone="warning"
                title="Invalid model registry configuration"
                message="Check config/models.yaml on the backend and restart it. Authentication and local storage can remain available, but model routing is disabled until the registry is valid."
              />
            )}
            <InlineError
              title="Could not load model registry"
              message={error ?? 'Try again in a moment.'}
              onRetry={onRefresh}
            />
          </div>
        )}

        {intelligence && status === 'error' && error && (
          <NoticeBanner
            tone="warning"
            title="Could not refresh routing data"
            message={error}
            actionLabel="Retry"
            onAction={onRefresh}
          />
        )}

        <section className="intel-section" aria-labelledby="intel-tools-heading">
          <header className="intel-section-head">
            <div>
              <h2 id="intel-tools-heading">Tool policy</h2>
              <p>
                Read-only view of the backend chat tool policy. Tool limits and approval rules
                are enforced on the backend.
              </p>
            </div>
            <button
              type="button"
              className="button button--small"
              onClick={onRefreshToolPolicy}
              disabled={toolPolicyStatus === 'loading'}
            >
              <RefreshIcon size={14} />
              {toolPolicyStatus === 'loading' ? 'Refreshing…' : 'Refresh policy'}
            </button>
          </header>

          {toolPolicyStatus === 'loading' && !toolPolicy && (
            <p className="policy-loading" role="status">
              Loading tool policy…
            </p>
          )}
          {toolPolicyError && !toolPolicy && (
            <p className="intel-warning" role="alert">
              Could not load tool policy: {toolPolicyError}
            </p>
          )}
          {toolPolicyError && toolPolicy && (
            <p className="intel-warning" role="alert">
              Could not refresh tool policy: {toolPolicyError}
            </p>
          )}
          {toolPolicy && (
            <dl className="tool-policy-facts">
              <div>
                <dt>Policy version</dt>
                <dd>{toolPolicy.version}</dd>
              </div>
              <div>
                <dt>Chat tools</dt>
                <dd>{toolPolicy.chat_tools_enabled ? 'Enabled' : 'Disabled'}</dd>
              </div>
              <div>
                <dt>Voice tools</dt>
                <dd>{toolPolicy.voice_chat_tools_enabled ? 'Enabled' : 'Disabled'}</dd>
              </div>
              <div>
                <dt>Policy auto-approve tools</dt>
                <dd>
                  {toolPolicy.auto_approve.length > 0
                    ? toolPolicy.auto_approve.join(', ')
                    : 'None'}
                </dd>
              </div>
              <div>
                <dt>Webpage URL scope</dt>
                <dd>{toolPolicy.read_webpage_auto_approve_scope.join(', ')}</dd>
              </div>
              <div>
                <dt>Max tool calls per turn</dt>
                <dd>{toolPolicy.limits.max_tool_calls_per_turn}</dd>
              </div>
              <div>
                <dt>Max model round trips per turn</dt>
                <dd>{toolPolicy.limits.max_model_round_trips_per_turn}</dd>
              </div>
              <div>
                <dt>Max web searches per turn</dt>
                <dd>{toolPolicy.limits.max_web_searches_per_turn}</dd>
              </div>
              <div>
                <dt>Max web searches per day</dt>
                <dd>{toolPolicy.limits.max_web_searches_per_day}</dd>
              </div>
              <div>
                <dt>Per-tool timeout</dt>
                <dd>{toolPolicy.limits.per_tool_timeout_seconds}s</dd>
              </div>
              <div>
                <dt>Turn timeout</dt>
                <dd>{toolPolicy.limits.turn_timeout_seconds}s</dd>
              </div>
              <div>
                <dt>Max tool result characters</dt>
                <dd>{toolPolicy.limits.max_tool_result_chars}</dd>
              </div>
              <div>
                <dt>Timezone</dt>
                <dd>{toolPolicy.timezone}</dd>
              </div>
            </dl>
          )}
        </section>

        <CustomProviderSection
          customProvider={customProvider}
          customProviderStatus={customProviderStatus}
          customProviderError={customProviderError}
          isSaving={isSavingCustomProvider}
          isFetchingModels={isFetchingCustomModels}
          onCreateConnection={onCreateCustomProviderConnection}
          onUpdateConnection={onUpdateCustomProviderConnection}
          onRemoveConnection={onRemoveCustomProviderConnection}
          onAddModels={onAddCustomProviderModels}
          onUpdateModel={onUpdateCustomProviderModel}
          onRemoveModel={onRemoveCustomProviderModel}
          onFetchModels={onFetchCustomProviderModels}
          onRefresh={onRefreshCustomProvider}
          onClearError={onClearCustomProviderError}
        />

        {intelligence && mode && (
          <>
            <section className="intel-section" aria-labelledby="intel-mode-heading">
              <header className="intel-section-head">
                <h2 id="intel-mode-heading">Routing mode</h2>
                <p>
                  Auto routing chooses an eligible model for each task and falls back in order.
                  Manual routing pins every request to one model; if it is unavailable, the
                  request fails clearly instead of silently falling back.
                </p>
              </header>

              <div className="mode-grid">
                <div className={`mode-card ${mode.mode === 'auto' ? 'is-active' : ''}`}>
                  <div className="mode-card-head">
                    <h3>Auto</h3>
                    {mode.mode === 'auto' && <span className="badge badge--accent">Active</span>}
                  </div>
                  <p>
                    Filters enabled, configured models by task category and required capabilities,
                    then uses the task fallback order, priority and health.
                  </p>
                  <button
                    type="button"
                    className="button button--small button--primary"
                    onClick={() => {
                      void onSetMode('auto', null);
                    }}
                    disabled={mode.mode === 'auto' || isUpdatingMode}
                  >
                    {mode.mode === 'auto' ? 'Auto routing active' : 'Use Auto routing'}
                  </button>
                </div>

                <div className={`mode-card ${mode.mode === 'manual' ? 'is-active' : ''}`}>
                  <div className="mode-card-head">
                    <h3>Manual</h3>
                    {mode.mode === 'manual' && (
                      <span className="badge badge--accent">Active</span>
                    )}
                  </div>
                  <p>
                    Pins requests to a specific available model. Change the selection in chat when
                    you need a one-message or conversation-only override.
                  </p>
                  <label className="routing-field-label" htmlFor={manualSelectId}>
                    Manual model
                  </label>
                  <select
                    id={manualSelectId}
                    className="intel-select"
                    value={selectedManualKey}
                    onChange={(event) => setManualChoice(event.target.value)}
                    disabled={isUpdatingMode || availableModels.length === 0}
                  >
                    {availableModels.length === 0 ? (
                      <option value="">No available models</option>
                    ) : (
                      availableModels.map((model) => (
                        <option key={model.key} value={model.key}>
                          {model.label} — {model.provider} / {model.model_id}
                        </option>
                      ))
                    )}
                  </select>
                  <button
                    type="button"
                    className="button button--small"
                    onClick={() => {
                      void onSetMode('manual', selectedManualKey);
                    }}
                    disabled={!selectedManualKey || isUpdatingMode || manualActive}
                  >
                    {manualActive ? 'Manual routing active' : 'Use manual routing'}
                  </button>
                </div>
              </div>

              {availableModels.length === 0 && (
                <p className="intel-warning" role="status">
                  No enabled, configured model is currently available. Fix provider credentials,
                  enable a model in config/models.yaml, or wait for a cooldown before sending.
                </p>
              )}

              <div className="policy-grid" aria-label="Routing policy">
                <div className="policy-card">
                  <span>Max attempts</span>
                  <strong>{intelligence.routing.max_attempts}</strong>
                  <small>One attempt per model in the ordered route.</small>
                </div>
                <div className="policy-card">
                  <span>Failure cooldown</span>
                  <strong>{intelligence.routing.cooldown_seconds}s</strong>
                  <small>Retryable failures temporarily cool down the model.</small>
                </div>
                <div className="policy-card">
                  <span>Quota</span>
                  <strong>{quotaLabel(intelligence.routing.quota)}</strong>
                  <small>Not guessed; shown as unknown until a reliable endpoint reports it.</small>
                </div>
              </div>
            </section>

            <section className="intel-section" aria-labelledby="intel-tasks-heading">
              <header className="intel-section-head">
                <h2 id="intel-tasks-heading">Task assignments &amp; fallback order</h2>
                <p>
                  Each task category uses its own ordered fallback list. Reorder a list to change
                  fallback preference, or reset it to the registry default order.
                </p>
              </header>

              <div className="task-route-list">
                {intelligence.task_categories.map((category) => {
                  const route = intelligence.task_routes[category];
                  if (!route) {
                    return null;
                  }
                  const categoryLabel = formatTaskCategory(category);
                  return (
                    <article
                      className="task-route-card"
                      key={category}
                      aria-label={`${categoryLabel} task route`}
                    >
                      <header className="task-route-head">
                        <div>
                          <h3>{categoryLabel}</h3>
                          <p className="model-key">{category}</p>
                        </div>
                        <div className="task-route-head-meta">
                          <span className="badge">
                            {route.custom_model_keys !== null
                              ? 'Custom order'
                              : 'Registry default order'}
                          </span>
                          {route.custom_model_keys !== null && (
                            <button
                              type="button"
                              className="button button--small button--quiet"
                              onClick={() => {
                                void onSetTaskRoute(category, []);
                              }}
                              disabled={isUpdatingTaskRoute}
                              aria-label={`Reset ${categoryLabel} route to defaults`}
                            >
                              Reset to defaults
                            </button>
                          )}
                        </div>
                      </header>

                      {route.model_keys.length === 0 ? (
                        <p className="intel-warning">No models are assigned to this task.</p>
                      ) : (
                        <ol className="task-route-models">
                          {route.model_keys.map((modelKey, index) => {
                            const model = modelByKey.get(modelKey);
                            const modelLabel = model?.label ?? modelKey;
                            return (
                              <li className="task-route-item" key={modelKey}>
                                <span className="task-route-index" aria-hidden="true">
                                  {index + 1}
                                </span>
                                <div className="task-route-model">
                                  <strong>{modelLabel}</strong>
                                  <span className="model-id">
                                    {model
                                      ? `${model.provider} / ${model.model_id}`
                                      : 'Model key is not present in the registry'}
                                  </span>
                                  <div className="badge-row">
                                    <span
                                      className={`badge ${
                                        model?.available ? 'badge--ok' : 'badge--warning'
                                      }`}
                                    >
                                      {model?.available
                                        ? 'Available'
                                        : `Unavailable: ${formatAvailabilityReason(
                                            model?.availability_reason,
                                          )}`}
                                    </span>
                                    {model && (
                                      <span className="badge">
                                        Health: {formatHealthStatus(model.health.status)}
                                      </span>
                                    )}
                                  </div>
                                </div>
                                <div className="task-route-actions">
                                  <button
                                    type="button"
                                    className="button button--small button--quiet"
                                    onClick={() =>
                                      moveRouteModel(
                                        category,
                                        route.model_keys,
                                        index,
                                        -1,
                                      )
                                    }
                                    disabled={index === 0 || isUpdatingTaskRoute}
                                    aria-label={`Move ${modelLabel} up in ${categoryLabel}`}
                                  >
                                    Up
                                  </button>
                                  <button
                                    type="button"
                                    className="button button--small button--quiet"
                                    onClick={() =>
                                      moveRouteModel(
                                        category,
                                        route.model_keys,
                                        index,
                                        1,
                                      )
                                    }
                                    disabled={
                                      index === route.model_keys.length - 1 ||
                                      isUpdatingTaskRoute
                                    }
                                    aria-label={`Move ${modelLabel} down in ${categoryLabel}`}
                                  >
                                    Down
                                  </button>
                                </div>
                              </li>
                            );
                          })}
                        </ol>
                      )}
                    </article>
                  );
                })}
              </div>
            </section>

            <section className="intel-section" aria-labelledby="intel-models-heading">
              <header className="intel-section-head">
                <h2 id="intel-models-heading">Model registry</h2>
                <p>
                  Models, capabilities, availability, warnings and recorded health. The test action
                  runs through the protected backend endpoint.
                </p>
              </header>

              {models.length === 0 ? (
                <p className="intel-warning">No models are defined in the registry.</p>
              ) : (
                <div className="model-grid">
                  {models.map((model) => (
                    <ModelCard
                      key={model.key}
                      model={model}
                      providerLabel={providerByKey.get(model.provider)?.label ?? model.provider}
                      testState={modelTestStates[model.key]}
                      onTest={() => onTestModel(model.key)}
                    />
                  ))}
                </div>
              )}
            </section>

            <section className="intel-section" aria-labelledby="intel-providers-heading">
              <header className="intel-section-head">
                <h2 id="intel-providers-heading">Providers</h2>
                <p>
                  Provider adapters are configured on the backend. Credentials are never included
                  in this page or returned by the API.
                </p>
              </header>

              {providers.length === 0 ? (
                <p className="intel-warning">No providers are defined in the registry.</p>
              ) : (
                <div className="provider-grid">
                  {providers.map((provider) => (
                    <article
                      className="provider-card"
                      key={provider.id}
                      aria-label={`${provider.label} provider`}
                    >
                      <header className="provider-card-head">
                        <div>
                          <h3>{provider.label}</h3>
                          <p className="model-id">
                            {provider.id} · {provider.adapter}
                          </p>
                        </div>
                        <div className="badge-row">
                          <span
                            className={`badge ${
                              provider.enabled ? 'badge--ok' : 'badge--warning'
                            }`}
                          >
                            {provider.enabled ? 'Enabled' : 'Disabled'}
                          </span>
                          <span
                            className={`badge ${
                              provider.configured ? 'badge--ok' : 'badge--warning'
                            }`}
                          >
                            {provider.configured ? 'Configured' : 'Not configured'}
                          </span>
                        </div>
                      </header>
                      <p className="model-id provider-url">{provider.base_url}</p>
                      <p className="provider-policy">{provider.data_policy}</p>
                      {provider.warnings.length > 0 && (
                        <ul className="warning-list">
                          {provider.warnings.map((warning) => (
                            <li key={warning}>{warning}</li>
                          ))}
                        </ul>
                      )}
                    </article>
                  ))}
                </div>
              )}
            </section>

            <p className="intelligence-footnote" role="status">
              <SparkIcon size={14} />
              <span>
                {isUpdatingMode || isUpdatingTaskRoute
                  ? 'Saving routing changes…'
                  : 'Routing changes are saved to the local backend and persist across restarts.'}
              </span>
            </p>
          </>
        )}
      </div>
    </section>
  );
}
