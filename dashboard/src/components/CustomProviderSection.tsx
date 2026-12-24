import { useId, useState } from 'react';
import type {
  CustomProviderConnectionCreateInput,
  CustomProviderConnectionInfo,
  CustomProviderConnectionUpdateInput,
  CustomProviderFetchModelsInput,
  CustomProviderFetchModelsResponse,
  CustomProviderInfo,
  CustomProviderModelInfo,
  CustomProviderModelUpdateInput,
  CustomProviderModelsAddInput,
} from '../api/types';
import type { LoadStatus } from '../hooks/useAthenaApp';
import { fullTimestamp } from '../lib/time';
import { AlertIcon, CloseIcon, RefreshIcon } from './Icons';

function timestampLabel(value: string | null): string {
  if (!value) {
    return 'unknown';
  }
  return fullTimestamp(value) || 'unknown';
}

function parseModelIds(value: string): string[] {
  return [
    ...new Set(
      value
        .split(/[\s,]+/)
        .map((item) => item.trim())
        .filter((item) => item.length > 0),
    ),
  ];
}

function CustomModelRow({
  model,
  isSaving,
  onUpdate,
  onRemove,
}: {
  model: CustomProviderModelInfo;
  isSaving: boolean;
  onUpdate: (
    modelKey: string,
    input: CustomProviderModelUpdateInput,
  ) => Promise<boolean> | void;
  onRemove: (modelKey: string) => Promise<boolean> | void;
}) {
  const fieldId = useId();
  const [label, setLabel] = useState(model.label);
  const [timeoutSeconds, setTimeoutSeconds] = useState(
    String(model.timeout_seconds),
  );
  const [supportsToolCalling, setSupportsToolCalling] = useState(
    model.supports_tool_calling,
  );
  const [confirmRemove, setConfirmRemove] = useState(false);

  const handleSave = async () => {
    await onUpdate(model.key, {
      label: label.trim(),
      timeout_seconds: Number(timeoutSeconds),
      supports_tool_calling: supportsToolCalling,
    });
  };

  return (
    <article
      className="custom-model-card"
      aria-label={`Custom model ${model.model_id}`}
    >
      <div className="custom-model-head">
        <div>
          <strong>{model.label}</strong>
          <span className="custom-provider-hint">
            {model.model_id} · key <code>{model.key}</code>
          </span>
        </div>
        <span className="badge">
          {supportsToolCalling ? 'Tool calling enabled' : 'Tool calling disabled'}
        </span>
      </div>

      <div className="custom-provider-grid">
        <div className="custom-provider-field">
          <label htmlFor={`${fieldId}-label`}>Model label</label>
          <input
            id={`${fieldId}-label`}
            type="text"
            value={label}
            onChange={(event) => setLabel(event.target.value)}
            placeholder="Defaults to the model ID"
            autoComplete="off"
            disabled={isSaving}
          />
        </div>
        <div className="custom-provider-field">
          <label htmlFor={`${fieldId}-timeout`}>Model timeout (seconds)</label>
          <input
            id={`${fieldId}-timeout`}
            type="number"
            min={1}
            max={600}
            step={1}
            value={timeoutSeconds}
            onChange={(event) => setTimeoutSeconds(event.target.value)}
            disabled={isSaving}
          />
        </div>
        <div className="custom-provider-field custom-provider-checkbox">
          <label htmlFor={`${fieldId}-tools`}>
            <input
              id={`${fieldId}-tools`}
              type="checkbox"
              checked={supportsToolCalling}
              onChange={(event) => setSupportsToolCalling(event.target.checked)}
              disabled={isSaving}
            />
            <span>Endpoint supports tool calling</span>
          </label>
        </div>
      </div>

      <div className="custom-provider-actions">
        <button
          type="button"
          className="button button--small"
          onClick={() => {
            void handleSave();
          }}
          disabled={isSaving}
        >
          {isSaving ? 'Saving…' : 'Save model'}
        </button>
        {!confirmRemove && (
          <button
            type="button"
            className="button button--small button--quiet"
            onClick={() => setConfirmRemove(true)}
            disabled={isSaving}
          >
            Remove model
          </button>
        )}
        {confirmRemove && (
          <>
            <button
              type="button"
              className="button button--small custom-provider-danger"
              onClick={() => {
                void onRemove(model.key);
              }}
              disabled={isSaving}
            >
              {isSaving ? 'Removing…' : 'Confirm model removal'}
            </button>
            <button
              type="button"
              className="button button--small button--quiet"
              onClick={() => setConfirmRemove(false)}
              disabled={isSaving}
            >
              Cancel
            </button>
          </>
        )}
      </div>
    </article>
  );
}

function ConnectionCard({
  connection,
  models,
  isSaving,
  isFetchingModels,
  onUpdate,
  onRemove,
  onFetchModels,
  onAddModels,
  onUpdateModel,
  onRemoveModel,
}: {
  connection: CustomProviderConnectionInfo;
  models: CustomProviderModelInfo[];
  isSaving: boolean;
  isFetchingModels: boolean;
  onUpdate: (
    connectionId: string,
    input: CustomProviderConnectionUpdateInput,
  ) => Promise<boolean> | void;
  onRemove: (connectionId: string) => Promise<boolean> | void;
  onFetchModels: (
    input: CustomProviderFetchModelsInput,
  ) => Promise<CustomProviderFetchModelsResponse | null> | void;
  onAddModels: (
    connectionId: string,
    input: CustomProviderModelsAddInput,
  ) => Promise<boolean> | void;
  onUpdateModel: (
    modelKey: string,
    input: CustomProviderModelUpdateInput,
  ) => Promise<boolean> | void;
  onRemoveModel: (modelKey: string) => Promise<boolean> | void;
}) {
  const fieldId = useId();
  const [name, setName] = useState(connection.name);
  const [baseUrl, setBaseUrl] = useState(connection.base_url);
  const [apiKey, setApiKey] = useState('');
  const [fetchedModels, setFetchedModels] = useState<string[]>([]);
  const [selectedFetched, setSelectedFetched] = useState<string[]>([]);
  const [modelIds, setModelIds] = useState('');
  const [timeoutSeconds, setTimeoutSeconds] = useState('30');
  const [supportsToolCalling, setSupportsToolCalling] = useState(false);
  const [confirmRemove, setConfirmRemove] = useState(false);

  const isHttpEndpoint = baseUrl.trim().toLowerCase().startsWith('http://');
  const configuredModelIds = new Set(models.map((model) => model.model_id));
  const availableFetched = fetchedModels.filter(
    (modelId) => !configuredModelIds.has(modelId),
  );
  const pendingModelIds = [
    ...new Set([...selectedFetched, ...parseModelIds(modelIds)]),
  ];

  const handleUpdate = async () => {
    const input: CustomProviderConnectionUpdateInput = {
      name: name.trim(),
      base_url: baseUrl.trim(),
    };
    if (apiKey.trim() !== '') {
      input.api_key = apiKey.trim();
    }
    const updated = await onUpdate(connection.id, input);
    if (updated) {
      setApiKey('');
    }
  };

  const handleFetch = async () => {
    const input: CustomProviderFetchModelsInput = {
      base_url: baseUrl.trim(),
      connection_id: connection.id,
    };
    if (apiKey.trim() !== '') {
      input.api_key = apiKey.trim();
    }
    const result = await onFetchModels(input);
    if (result?.models) {
      setFetchedModels(result.models);
      setSelectedFetched((previous) =>
        previous.filter((modelId) => result.models.includes(modelId)),
      );
    }
  };

  const handleAddModels = async () => {
    if (pendingModelIds.length === 0) {
      return;
    }
    const added = await onAddModels(connection.id, {
      model_ids: pendingModelIds,
      timeout_seconds: Number(timeoutSeconds),
      supports_tool_calling: supportsToolCalling,
    });
    if (added) {
      setModelIds('');
      setSelectedFetched([]);
      setFetchedModels([]);
      setTimeoutSeconds('30');
      setSupportsToolCalling(false);
    }
  };

  const toggleFetchedModel = (modelId: string) => {
    setSelectedFetched((previous) =>
      previous.includes(modelId)
        ? previous.filter((item) => item !== modelId)
        : [...previous, modelId],
    );
  };

  return (
    <article
      className="custom-connection-card"
      aria-label={`Custom connection ${connection.name}`}
    >
      <div className="custom-provider-summary">
        <div className="custom-provider-summary-head">
          <h3>{connection.name}</h3>
          <div className="badge-row">
            <span className="badge badge--ok">API key: saved</span>
            <span className="badge">
              {models.length} {models.length === 1 ? 'model' : 'models'}
            </span>
            <span className="badge">ID: {connection.id}</span>
          </div>
        </div>
        <dl className="custom-provider-facts">
          <div>
            <dt>Base URL</dt>
            <dd>{connection.base_url}</dd>
          </div>
          <div>
            <dt>Updated</dt>
            <dd>{timestampLabel(connection.updated_at)}</dd>
          </div>
        </dl>
        <p className="custom-provider-hint">
          Only the API key presence is reported back; the saved key is never
          displayed. Requests to this connection send conversation content to the
          base URL above. The endpoint&apos;s data policy is unknown; review its
          data handling before selecting its models.
        </p>
        {isHttpEndpoint && (
          <p className="intel-warning" role="status">
            This base URL uses unencrypted HTTP. Prefer HTTPS unless you control a
            local endpoint.
          </p>
        )}
      </div>

      <form
        className="custom-provider-form"
        onSubmit={(event) => {
          event.preventDefault();
          void handleUpdate();
        }}
      >
        <div className="custom-provider-grid">
          <div className="custom-provider-field">
            <label htmlFor={`${fieldId}-name`}>Connection name</label>
            <input
              id={`${fieldId}-name`}
              type="text"
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="Defaults to the endpoint hostname"
              autoComplete="off"
              disabled={isSaving}
            />
          </div>
          <div className="custom-provider-field">
            <label htmlFor={`${fieldId}-base-url`}>Base URL</label>
            <input
              id={`${fieldId}-base-url`}
              type="url"
              inputMode="url"
              value={baseUrl}
              onChange={(event) => setBaseUrl(event.target.value)}
              placeholder="https://provider.example/v1"
              required
              autoComplete="off"
              disabled={isSaving}
            />
          </div>
          <div className="custom-provider-field">
            <label htmlFor={`${fieldId}-api-key`}>API key</label>
            <input
              id={`${fieldId}-api-key`}
              type="password"
              value={apiKey}
              onChange={(event) => setApiKey(event.target.value)}
              placeholder="Leave blank to keep the saved key"
              autoComplete="off"
              spellCheck={false}
              disabled={isSaving || isFetchingModels}
            />
            <span className="custom-provider-hint">
              Write-only. Changing the base URL requires entering a new key.
            </span>
          </div>
        </div>

        <div className="custom-provider-actions">
          <button
            type="submit"
            className="button button--small button--primary"
            disabled={isSaving || isFetchingModels}
          >
            {isSaving ? 'Saving…' : 'Save connection'}
          </button>
          <button
            type="button"
            className="button button--small"
            onClick={() => {
              void handleFetch();
            }}
            disabled={isFetchingModels || isSaving || baseUrl.trim() === ''}
          >
            {isFetchingModels ? 'Fetching models…' : 'Fetch models'}
          </button>
          {!confirmRemove && (
            <button
              type="button"
              className="button button--small button--quiet"
              onClick={() => setConfirmRemove(true)}
              disabled={isSaving}
            >
              Remove connection
            </button>
          )}
          {confirmRemove && (
            <>
              <button
                type="button"
                className="button button--small custom-provider-danger"
                onClick={() => {
                  void onRemove(connection.id);
                }}
                disabled={isSaving}
              >
                {isSaving ? 'Removing…' : 'Confirm connection removal'}
              </button>
              <button
                type="button"
                className="button button--small button--quiet"
                onClick={() => setConfirmRemove(false)}
                disabled={isSaving}
              >
                Cancel
              </button>
            </>
          )}
        </div>
      </form>

      <div className="custom-models-section">
        <h4>Models on this connection</h4>
        {models.length === 0 ? (
          <p className="custom-provider-hint">
            No models added yet. Add one or more exact model IDs below.
          </p>
        ) : (
          models.map((model) => (
            <CustomModelRow
              key={`${model.key}:${model.updated_at}`}
              model={model}
              isSaving={isSaving}
              onUpdate={onUpdateModel}
              onRemove={onRemoveModel}
            />
          ))
        )}
      </div>

      <form
        className="custom-provider-form custom-add-models"
        onSubmit={(event) => {
          event.preventDefault();
          void handleAddModels();
        }}
      >
        <h3>Add models to {connection.name}</h3>
        <div className="custom-provider-grid">
          <div className="custom-provider-field">
            <label htmlFor={`${fieldId}-model-ids`}>Model IDs</label>
            <input
              id={`${fieldId}-model-ids`}
              type="text"
              value={modelIds}
              onChange={(event) => setModelIds(event.target.value)}
              placeholder="model-a, model-b"
              autoComplete="off"
              spellCheck={false}
              disabled={isSaving}
            />
            <span className="custom-provider-hint">
              One or more exact model IDs, separated by commas or new lines.
            </span>
          </div>
          <div className="custom-provider-field">
            <label htmlFor={`${fieldId}-model-timeout`}>
              New model timeout (seconds)
            </label>
            <input
              id={`${fieldId}-model-timeout`}
              type="number"
              min={1}
              max={600}
              step={1}
              value={timeoutSeconds}
              onChange={(event) => setTimeoutSeconds(event.target.value)}
              disabled={isSaving}
            />
          </div>
          <div className="custom-provider-field custom-provider-checkbox">
            <label htmlFor={`${fieldId}-model-tools`}>
              <input
                id={`${fieldId}-model-tools`}
                type="checkbox"
                checked={supportsToolCalling}
                onChange={(event) =>
                  setSupportsToolCalling(event.target.checked)
                }
                disabled={isSaving}
              />
              <span>Endpoint supports tool calling</span>
            </label>
            <span className="custom-provider-hint">
              Off by default. Enable only if this endpoint reliably supports
              OpenAI-style function calling.
            </span>
          </div>
        </div>

        {availableFetched.length > 0 && (
          <fieldset className="custom-fetched-models">
            <legend>Fetched models</legend>
            {availableFetched.map((modelId) => (
              <label key={modelId} className="custom-fetched-option">
                <input
                  type="checkbox"
                  checked={selectedFetched.includes(modelId)}
                  onChange={() => toggleFetchedModel(modelId)}
                  disabled={isSaving}
                />
                <span>{modelId}</span>
              </label>
            ))}
          </fieldset>
        )}

        <div className="custom-provider-actions">
          <button
            type="submit"
            className="button button--small button--primary"
            disabled={isSaving || pendingModelIds.length === 0}
          >
            {isSaving ? 'Saving…' : 'Add models'}
          </button>
        </div>
        <p className="custom-provider-hint">
          Fetching models calls the backend, which contacts{' '}
          <code>{'{base_url}'}/models</code> with the supplied or saved key for
          this connection; adding models does not test chat completion.
        </p>
      </form>
    </article>
  );
}

function AddConnectionForm({
  isSaving,
  isFetchingModels,
  onCreate,
}: {
  isSaving: boolean;
  isFetchingModels: boolean;
  onCreate: (
    input: CustomProviderConnectionCreateInput,
  ) => Promise<boolean> | void;
}) {
  const fieldId = useId();
  const [name, setName] = useState('');
  const [baseUrl, setBaseUrl] = useState('');
  const [apiKey, setApiKey] = useState('');

  const handleSubmit = async () => {
    const created = await onCreate({
      name: name.trim(),
      base_url: baseUrl.trim(),
      api_key: apiKey,
    });
    if (created) {
      setName('');
      setBaseUrl('');
      setApiKey('');
    }
  };

  return (
    <form
      className="custom-provider-form"
      aria-label="Add custom connection"
      onSubmit={(event) => {
        event.preventDefault();
        void handleSubmit();
      }}
    >
      <h3>Add connection</h3>
      <div className="custom-provider-grid">
        <div className="custom-provider-field">
          <label htmlFor={`${fieldId}-name`}>New connection name (optional)</label>
          <input
            id={`${fieldId}-name`}
            type="text"
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="Defaults to the endpoint hostname"
            autoComplete="off"
            disabled={isSaving}
          />
        </div>
        <div className="custom-provider-field">
          <label htmlFor={`${fieldId}-base-url`}>New connection base URL</label>
          <input
            id={`${fieldId}-base-url`}
            type="url"
            inputMode="url"
            value={baseUrl}
            onChange={(event) => setBaseUrl(event.target.value)}
            placeholder="https://provider.example/v1"
            required
            autoComplete="off"
            disabled={isSaving}
          />
        </div>
        <div className="custom-provider-field">
          <label htmlFor={`${fieldId}-api-key`}>New connection API key</label>
          <input
            id={`${fieldId}-api-key`}
            type="password"
            value={apiKey}
            onChange={(event) => setApiKey(event.target.value)}
            placeholder="Enter API key"
            required
            autoComplete="off"
            spellCheck={false}
            disabled={isSaving || isFetchingModels}
          />
          <span className="custom-provider-hint">
            Write-only: sent only to the backend and stored in its protected
            credential file, never in the database, logs or browser storage.
          </span>
        </div>
      </div>
      <div className="custom-provider-actions">
        <button
          type="submit"
          className="button button--small button--primary"
          disabled={isSaving || isFetchingModels}
        >
          {isSaving ? 'Adding…' : 'Add connection'}
        </button>
      </div>
    </form>
  );
}

export function CustomProviderSection({
  customProvider,
  customProviderStatus,
  customProviderError,
  isSaving,
  isFetchingModels,
  onCreateConnection,
  onUpdateConnection,
  onRemoveConnection,
  onAddModels,
  onUpdateModel,
  onRemoveModel,
  onFetchModels,
  onRefresh,
  onClearError,
}: {
  customProvider: CustomProviderInfo | null;
  customProviderStatus: LoadStatus;
  customProviderError: string | null;
  isSaving: boolean;
  isFetchingModels: boolean;
  onCreateConnection: (
    input: CustomProviderConnectionCreateInput,
  ) => Promise<boolean> | void;
  onUpdateConnection: (
    connectionId: string,
    input: CustomProviderConnectionUpdateInput,
  ) => Promise<boolean> | void;
  onRemoveConnection: (connectionId: string) => Promise<boolean> | void;
  onAddModels: (
    connectionId: string,
    input: CustomProviderModelsAddInput,
  ) => Promise<boolean> | void;
  onUpdateModel: (
    modelKey: string,
    input: CustomProviderModelUpdateInput,
  ) => Promise<boolean> | void;
  onRemoveModel: (modelKey: string) => Promise<boolean> | void;
  onFetchModels: (
    input: CustomProviderFetchModelsInput,
  ) => Promise<CustomProviderFetchModelsResponse | null> | void;
  onRefresh: () => void;
  onClearError: () => void;
}) {
  const connections = customProvider?.connections ?? [];
  const models = customProvider?.models ?? [];

  return (
    <section
      className="intel-section"
      aria-labelledby="intel-custom-provider-heading"
    >
      <header className="intel-section-head">
        <div>
          <h2 id="intel-custom-provider-heading">
            Custom OpenAI-compatible connections
          </h2>
          <p>
            Connect one or more OpenAI-compatible endpoints, each with its own
            base URL and API key, and expose multiple model IDs per connection.
            Keys are sent only to the backend and saved in a protected credential
            file, never in the database, logs or browser storage. Custom models
            are opt-in: they are excluded from automatic routing and fallback
            until you explicitly select them in routing mode, task assignments or
            a conversation override. The custom endpoints&apos; data handling and
            retention policies are unknown — send data only if you trust the
            provider.
          </p>
        </div>
        <button
          type="button"
          className="button button--small"
          onClick={onRefresh}
          disabled={customProviderStatus === 'loading'}
        >
          <RefreshIcon size={14} />
          {customProviderStatus === 'loading'
            ? 'Refreshing…'
            : 'Refresh connections'}
        </button>
      </header>

      {customProviderStatus === 'loading' && !customProvider && (
        <p className="policy-loading" role="status">
          Loading custom connections…
        </p>
      )}
      {customProviderError && (
        <div className="intel-action-error" role="alert">
          <AlertIcon size={17} />
          <p>{customProviderError}</p>
          <button
            type="button"
            className="icon-button icon-button--small"
            onClick={onClearError}
            aria-label="Dismiss custom provider error"
          >
            <CloseIcon size={15} />
          </button>
        </div>
      )}
      {customProviderStatus === 'error' && !customProvider && (
        <p className="intel-warning" role="alert">
          Could not load custom connection settings. Use Refresh connections to
          try again.
        </p>
      )}

      {connections.length === 0 && (
        <p className="custom-provider-hint">
          No custom connections configured yet. Add one below using its base URL
          and API key, then fetch or enter model IDs.
        </p>
      )}

      {connections.map((connection) => (
        <ConnectionCard
          key={`${connection.id}:${connection.updated_at}`}
          connection={connection}
          models={models.filter(
            (model) => model.connection_id === connection.id,
          )}
          isSaving={isSaving}
          isFetchingModels={isFetchingModels}
          onUpdate={onUpdateConnection}
          onRemove={onRemoveConnection}
          onFetchModels={onFetchModels}
          onAddModels={onAddModels}
          onUpdateModel={onUpdateModel}
          onRemoveModel={onRemoveModel}
        />
      ))}

      <AddConnectionForm
        isSaving={isSaving}
        isFetchingModels={isFetchingModels}
        onCreate={onCreateConnection}
      />
    </section>
  );
}
