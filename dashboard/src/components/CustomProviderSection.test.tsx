import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import type {
  CustomProviderConnectionCreateInput,
  CustomProviderConnectionUpdateInput,
  CustomProviderFetchModelsInput,
  CustomProviderInfo,
  CustomProviderModelUpdateInput,
  CustomProviderModelsAddInput,
} from '../api/types';
import { NOW_ISO } from '../test/fakes';
import { CustomProviderSection } from './CustomProviderSection';

const providerInfo: CustomProviderInfo = {
  configured: true,
  provider_id: 'custom-openai',
  connections: [
    {
      id: 'conn-one',
      name: 'Synthetic One',
      base_url: 'https://one.example.invalid/v1',
      api_key_configured: true,
      model_count: 2,
      created_at: NOW_ISO,
      updated_at: NOW_ISO,
    },
    {
      id: 'conn-two',
      name: 'Synthetic Two',
      base_url: 'http://two.example.invalid/v1',
      api_key_configured: true,
      model_count: 1,
      created_at: NOW_ISO,
      updated_at: NOW_ISO,
    },
  ],
  models: [
    {
      key: 'custom-model-a',
      connection_id: 'conn-one',
      model_id: 'model-a',
      label: 'Model A',
      timeout_seconds: 30,
      supports_tool_calling: false,
      created_at: NOW_ISO,
      updated_at: NOW_ISO,
    },
    {
      key: 'custom-model-b',
      connection_id: 'conn-one',
      model_id: 'model-b',
      label: 'Model B',
      timeout_seconds: 30,
      supports_tool_calling: true,
      created_at: NOW_ISO,
      updated_at: NOW_ISO,
    },
    {
      key: 'custom-model-c',
      connection_id: 'conn-two',
      model_id: 'model-c',
      label: 'Model C',
      timeout_seconds: 30,
      supports_tool_calling: false,
      created_at: NOW_ISO,
      updated_at: NOW_ISO,
    },
  ],
  model_key: 'custom-model-a',
  label: 'Model A',
  base_url: 'https://one.example.invalid/v1',
  model_id: 'model-a',
  timeout_seconds: 30,
  supports_tool_calling: false,
  api_key_configured: true,
  updated_at: NOW_ISO,
};

function makeCallbacks() {
  return {
    onCreateConnection: vi.fn(
      async (_input: CustomProviderConnectionCreateInput) => true,
    ),
    onUpdateConnection: vi.fn(
      async (
        _connectionId: string,
        _input: CustomProviderConnectionUpdateInput,
      ) => true,
    ),
    onRemoveConnection: vi.fn(async (_connectionId: string) => true),
    onAddModels: vi.fn(
      async (_connectionId: string, _input: CustomProviderModelsAddInput) =>
        true,
    ),
    onUpdateModel: vi.fn(
      async (_modelKey: string, _input: CustomProviderModelUpdateInput) => true,
    ),
    onRemoveModel: vi.fn(async (_modelKey: string) => true),
    onFetchModels: vi.fn(async (_input: CustomProviderFetchModelsInput) => ({
      models: ['model-a', 'model-d', 'model-e'],
    })),
    onRefresh: vi.fn(),
    onClearError: vi.fn(),
  };
}

function renderSection(
  overrides: Partial<CustomProviderInfo | null> = {},
  callbacks = makeCallbacks(),
) {
  const customProvider =
    overrides === null
      ? null
      : { ...providerInfo, ...overrides };
  render(
    <CustomProviderSection
      customProvider={customProvider}
      customProviderStatus="ready"
      customProviderError={null}
      isSaving={false}
      isFetchingModels={false}
      {...callbacks}
    />,
  );
  return callbacks;
}

describe('CustomProviderSection', () => {
  it('renders multiple connections, groups models per connection, and keeps warnings visible', () => {
    renderSection();

    expect(
      screen.getByRole('heading', {
        name: 'Custom OpenAI-compatible connections',
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/excluded from automatic routing and fallback/i),
    ).toBeInTheDocument();
    expect(
      screen.getByText(/retention policies are unknown/i),
    ).toBeInTheDocument();

    const one = screen.getByRole('article', {
      name: 'Custom connection Synthetic One',
    });
    const two = screen.getByRole('article', {
      name: 'Custom connection Synthetic Two',
    });
    expect(within(one).getByText('API key: saved')).toBeInTheDocument();
    expect(within(one).getByText('2 models')).toBeInTheDocument();
    expect(
      within(one).getByRole('article', { name: 'Custom model model-a' }),
    ).toBeInTheDocument();
    expect(
      within(one).getByRole('article', { name: 'Custom model model-b' }),
    ).toBeInTheDocument();
    expect(
      within(one).queryByRole('article', { name: 'Custom model model-c' }),
    ).toBeNull();
    expect(
      within(two).getByRole('article', { name: 'Custom model model-c' }),
    ).toBeInTheDocument();
    expect(within(two).getByText(/uses unencrypted HTTP/i)).toBeInTheDocument();
  });

  it('adds a connection and updates connection fields with an explicit key replacement only', async () => {
    const user = userEvent.setup();
    const callbacks = renderSection();

    const addForm = screen.getByRole('form', {
      name: 'Add custom connection',
    });
    await user.type(
      within(addForm).getByLabelText('New connection name (optional)'),
      'Synthetic Three',
    );
    await user.type(
      within(addForm).getByLabelText('New connection base URL'),
      'https://three.example.invalid/v1',
    );
    await user.type(
      within(addForm).getByLabelText('New connection API key'),
      'synthetic-add-key',
    );
    await user.click(
      within(addForm).getByRole('button', { name: 'Add connection' }),
    );

    await waitFor(() =>
      expect(callbacks.onCreateConnection).toHaveBeenCalledWith({
        name: 'Synthetic Three',
        base_url: 'https://three.example.invalid/v1',
        api_key: 'synthetic-add-key',
      }),
    );
    expect(
      within(addForm).getByLabelText('New connection name (optional)'),
    ).toHaveValue('');
    expect(
      within(addForm).getByLabelText('New connection API key'),
    ).toHaveValue('');

    const one = screen.getByRole('article', {
      name: 'Custom connection Synthetic One',
    });
    const nameInput = within(one).getByLabelText('Connection name');
    await user.clear(nameInput);
    await user.type(nameInput, 'Synthetic One Renamed');
    await user.click(
      within(one).getByRole('button', { name: 'Save connection' }),
    );

    await waitFor(() =>
      expect(callbacks.onUpdateConnection).toHaveBeenCalledWith('conn-one', {
        name: 'Synthetic One Renamed',
        base_url: 'https://one.example.invalid/v1',
      }),
    );
    expect(callbacks.onUpdateConnection.mock.calls[0][1]).not.toHaveProperty(
      'api_key',
    );

    const keyInput = within(one).getByLabelText('API key');
    await user.type(keyInput, 'synthetic-replacement-key');
    await user.click(
      within(one).getByRole('button', { name: 'Save connection' }),
    );
    await waitFor(() =>
      expect(callbacks.onUpdateConnection).toHaveBeenLastCalledWith(
        'conn-one',
        {
          name: 'Synthetic One Renamed',
          base_url: 'https://one.example.invalid/v1',
          api_key: 'synthetic-replacement-key',
        },
      ),
    );
    await waitFor(() => expect(keyInput).toHaveValue(''));
  });

  it('fetches models per connection, adds fetched and manual IDs, and edits or removes models and connections', async () => {
    const user = userEvent.setup();
    const callbacks = renderSection();

    const one = screen.getByRole('article', {
      name: 'Custom connection Synthetic One',
    });
    await user.click(within(one).getByRole('button', { name: 'Fetch models' }));
    await waitFor(() =>
      expect(callbacks.onFetchModels).toHaveBeenLastCalledWith({
        base_url: 'https://one.example.invalid/v1',
        connection_id: 'conn-one',
      }),
    );
    expect(callbacks.onFetchModels.mock.calls[0][0]).not.toHaveProperty(
      'api_key',
    );

    const keyInput = within(one).getByLabelText('API key');
    await user.type(keyInput, 'synthetic-fetch-key');
    await user.click(within(one).getByRole('button', { name: 'Fetch models' }));
    await waitFor(() =>
      expect(callbacks.onFetchModels).toHaveBeenLastCalledWith({
        base_url: 'https://one.example.invalid/v1',
        connection_id: 'conn-one',
        api_key: 'synthetic-fetch-key',
      }),
    );

    const addModelsForm = within(one)
      .getByRole('heading', { name: 'Add models to Synthetic One' })
      .closest('form') as HTMLFormElement;
    expect(
      within(addModelsForm).queryByRole('checkbox', { name: 'model-a' }),
    ).toBeNull();
    await user.click(
      await within(addModelsForm).findByRole('checkbox', { name: 'model-d' }),
    );
    const modelIdInput = within(addModelsForm).getByLabelText('Model IDs');
    await user.type(modelIdInput, 'model-e, model-f');
    const timeoutInput = within(addModelsForm).getByLabelText(
      'New model timeout (seconds)',
    );
    await user.clear(timeoutInput);
    await user.type(timeoutInput, '45');
    await user.click(
      within(addModelsForm).getByRole('checkbox', {
        name: 'Endpoint supports tool calling',
      }),
    );
    await user.click(
      within(addModelsForm).getByRole('button', { name: 'Add models' }),
    );

    await waitFor(() =>
      expect(callbacks.onAddModels).toHaveBeenCalledWith('conn-one', {
        model_ids: ['model-d', 'model-e', 'model-f'],
        timeout_seconds: 45,
        supports_tool_calling: true,
      }),
    );
    expect(modelIdInput).toHaveValue('');
    expect(
      within(addModelsForm).queryByRole('checkbox', { name: 'model-d' }),
    ).toBeNull();

    const modelCard = within(one).getByRole('article', {
      name: 'Custom model model-a',
    });
    const labelInput = within(modelCard).getByLabelText('Model label');
    await user.clear(labelInput);
    await user.type(labelInput, 'Model A Updated');
    const modelTimeout = within(modelCard).getByLabelText(
      'Model timeout (seconds)',
    );
    await user.clear(modelTimeout);
    await user.type(modelTimeout, '75');
    await user.click(
      within(modelCard).getByRole('checkbox', {
        name: 'Endpoint supports tool calling',
      }),
    );
    await user.click(
      within(modelCard).getByRole('button', { name: 'Save model' }),
    );
    await waitFor(() =>
      expect(callbacks.onUpdateModel).toHaveBeenCalledWith('custom-model-a', {
        label: 'Model A Updated',
        timeout_seconds: 75,
        supports_tool_calling: true,
      }),
    );

    await user.click(
      within(modelCard).getByRole('button', { name: 'Remove model' }),
    );
    expect(callbacks.onRemoveModel).not.toHaveBeenCalled();
    await user.click(
      within(modelCard).getByRole('button', {
        name: 'Confirm model removal',
      }),
    );
    await waitFor(() =>
      expect(callbacks.onRemoveModel).toHaveBeenCalledWith('custom-model-a'),
    );

    await user.click(
      within(one).getByRole('button', { name: 'Remove connection' }),
    );
    expect(callbacks.onRemoveConnection).not.toHaveBeenCalled();
    await user.click(
      within(one).getByRole('button', {
        name: 'Confirm connection removal',
      }),
    );
    await waitFor(() =>
      expect(callbacks.onRemoveConnection).toHaveBeenCalledWith('conn-one'),
    );
  });

  it('shows custom provider loading and error states and clears errors', async () => {
    const user = userEvent.setup();
    const callbacks = makeCallbacks();
    const { rerender } = render(
      <CustomProviderSection
        customProvider={null}
        customProviderStatus="loading"
        customProviderError={null}
        isSaving={false}
        isFetchingModels={false}
        {...callbacks}
      />,
    );
    expect(screen.getByText('Loading custom connections…')).toBeInTheDocument();

    rerender(
      <CustomProviderSection
        customProvider={null}
        customProviderStatus="error"
        customProviderError="Custom connection failed."
        isSaving={false}
        isFetchingModels={false}
        {...callbacks}
      />,
    );
    expect(screen.getByText('Custom connection failed.')).toBeInTheDocument();
    expect(
      screen.getByText(/could not load custom connection settings/i),
    ).toBeInTheDocument();
    await user.click(
      screen.getByRole('button', { name: 'Dismiss custom provider error' }),
    );
    expect(callbacks.onClearError).toHaveBeenCalled();
  });
});
