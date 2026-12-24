import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { App } from './App';
import type {
  BriefingItem,
  BriefingItemsResponse,
  CaptureStatusResponse,
  ImageUploadResponse,
  InboxItem,
  InboxListResponse,
  Space,
  UiState,
} from './api/types';
import { FakeAthenaApi } from './test/fakes';

vi.mock('./lib/imageAttach', async (importOriginal) => {
  const actual = (await importOriginal()) as Record<string, unknown>;
  return {
    ...actual,
    prepareImageFile: vi.fn(async (file: File) => ({
      bytes: new Uint8Array([9, 8, 7]),
      mimeType: file.type === 'image/png' ? 'image/png' : 'image/jpeg',
      width: 12,
      height: 12,
    })),
  };
});

afterEach(() => {
  window.history.replaceState({}, '', '/');
});

async function openChat() {
  const nav = await screen.findByRole('navigation', { name: 'Workspace' });
  const { fireEvent } = await import('@testing-library/react');
  fireEvent.click(within(nav).getByRole('button', { name: 'Chat' }));
}

const space: Space = {
  id: 'space-1',
  name: 'Thesis',
  instructions: 'Keep answers concise.',
  created_at: '2026-12-24T10:00:00.000Z',
  updated_at: '2026-12-24T10:00:00.000Z',
};

const inboxItem: InboxItem = {
  id: 'inbox-1',
  source: 'gmail',
  space_id: null,
  title: 'Synthetic inbox item',
  summary: 'A short synthetic summary.',
  status: 'new',
  created_at: '2026-12-24T10:00:00.000Z',
  updated_at: '2026-12-24T10:00:00.000Z',
};

const briefingItem: BriefingItem = {
  id: 'brief-1',
  kind: 'task_deadline',
  ref_id: 'task-1',
  title: 'Chapter deadline',
  body: 'Finish the draft.',
  due_at: '2026-12-25T18:00:00.000Z',
  deliver_at: '2026-12-24T18:00:00.000Z',
  status: 'pending',
  created_at: '2026-12-24T10:00:00.000Z',
  delivered_at: null,
};

class WorkspaceFakeApi extends FakeAthenaApi {
  savedStates: UiState[] = [];
  spaces: Space[] = [{ ...space }];
  inbox: InboxItem[] = [{ ...inboxItem }];
  briefings: BriefingItem[] = [{ ...briefingItem }];
  captureEnabled = { gmail_enabled: false, drive_enabled: false };

  listSpaces = vi.fn(async () => this.spaces.map((item) => ({ ...item })));

  createSpace = vi.fn(async (input: { name: string; instructions?: string }) => {
    const created: Space = {
      id: `space-${this.spaces.length + 1}`,
      name: input.name,
      instructions: input.instructions ?? '',
      created_at: '2026-12-24T11:00:00.000Z',
      updated_at: '2026-12-24T11:00:00.000Z',
    };
    this.spaces = [...this.spaces, created];
    return { ...created };
  });

  updateSpace = vi.fn(async (spaceId: string, input: { name?: string }) => {
    const existing = this.spaces.find((item) => item.id === spaceId) ?? space;
    return { ...existing, name: input.name ?? existing.name };
  });

  deleteSpace = vi.fn(async (spaceId: string) => {
    this.spaces = this.spaces.filter((item) => item.id !== spaceId);
    return { deleted: true as const, id: spaceId };
  });

  getUiState = vi.fn(async (): Promise<UiState> => ({
    last_conversation_id: null,
    scroll_offsets: {},
    active_space_id: null,
  }));

  saveUiState = vi.fn(async (state: UiState): Promise<UiState> => {
    this.savedStates.push(state);
    return state;
  });

  getCaptureStatus = vi.fn(
    async (): Promise<CaptureStatusResponse> => ({
      enabled: { ...this.captureEnabled },
      gmail_available: true,
      drive_available: false,
      gmail_label: 'athena',
      drive_folder: 'Athena Inbox',
      min_poll_interval_seconds: 300,
      auto_accept: false,
    }),
  );

  updateCaptureSettings = vi.fn(
    async (input: { gmail_enabled?: boolean; drive_enabled?: boolean }) => {
      this.captureEnabled = {
        gmail_enabled: input.gmail_enabled ?? this.captureEnabled.gmail_enabled,
        drive_enabled: input.drive_enabled ?? this.captureEnabled.drive_enabled,
      };
      return this.getCaptureStatus();
    },
  );

  pollCapture = vi.fn(async () => {
    this.inbox = [
      {
        ...inboxItem,
        id: 'inbox-2',
        title: 'Newly captured item',
      },
      ...this.inbox,
    ];
    return {
      captured: 1,
      sources: [{ source: 'gmail', enabled: true, captured: 1, skipped: 0 }],
    };
  });

  listInbox = vi.fn(async (): Promise<InboxListResponse> => ({
    items: this.inbox.map((item) => ({ ...item })),
    total: this.inbox.length,
    limit: 50,
    offset: 0,
  }));

  updateInboxItem = vi.fn(async (itemId: string, status: InboxItem['status']) => {
    this.inbox = this.inbox.map((item) =>
      item.id === itemId ? { ...item, status } : item,
    );
    return { ...(this.inbox.find((item) => item.id === itemId) ?? inboxItem) };
  });

  listBriefingItems = vi.fn(async (): Promise<BriefingItemsResponse> => ({
    briefings: this.briefings.map((item) => ({ ...item })),
    total: this.briefings.length,
    limit: 100,
    offset: 0,
  }));

  refreshBriefingItems = vi.fn(async () => ({
    enabled: true,
    generated_tasks: 1,
    generated_calendar: 0,
    delivered: 0,
    errors: [],
  }));

  uploadImage = vi.fn(
    async (
      _data: Blob | ArrayBuffer | Uint8Array,
      mimeType: string,
    ): Promise<ImageUploadResponse> => ({
      image: {
        id: 'img-default',
        mime_type: mimeType === 'image/png' ? 'image/png' : 'image/jpeg',
        bytes: 3,
        expires_at: '2026-12-24T10:10:00.000Z',
      },
      vision_available: true,
    }),
  );

  dismissBriefingItem = vi.fn(async (briefingId: string) => {
    this.briefings = this.briefings.map((item) =>
      item.id === briefingId ? { ...item, status: 'dismissed' } : item,
    );
    return { ...(this.briefings.find((item) => item.id === briefingId) ?? briefingItem) };
  });
}

describe('Phase 4 Workspace page', () => {
  it('manages active space, capture, inbox review and briefings', async () => {
    const user = userEvent.setup();
    const api = new WorkspaceFakeApi('live');
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Workspace' }));

    expect(
      await screen.findByRole('heading', { name: 'Workspace', level: 1 }),
    ).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Thesis', level: 3 })).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Use as active space' }));
    await waitFor(() =>
      expect(api.saveUiState).toHaveBeenCalledWith(
        expect.objectContaining({ active_space_id: 'space-1' }),
      ),
    );
    expect(await screen.findByRole('button', { name: 'Clear active space' })).toBeInTheDocument();
    await waitFor(() =>
      expect((screen.getByLabelText('Active space') as HTMLSelectElement).value).toBe(
        'space-1',
      ),
    );

    await user.type(screen.getByLabelText('Space name'), 'Lab');
    await user.type(
      screen.getByLabelText('Space instructions (optional)'),
      'Focus on experiments.',
    );
    await user.click(screen.getByRole('button', { name: 'Create space' }));
    await waitFor(() =>
      expect(api.createSpace).toHaveBeenCalledWith({
        name: 'Lab',
        instructions: 'Focus on experiments.',
      }),
    );
    expect(await screen.findByRole('heading', { name: 'Lab', level: 3 })).toBeInTheDocument();

    const gmailToggle = screen.getByLabelText(
      'Capture from Gmail label “athena”',
    ) as HTMLInputElement;
    expect(gmailToggle).not.toBeChecked();
    await user.click(gmailToggle);
    await waitFor(() =>
      expect(api.updateCaptureSettings).toHaveBeenCalledWith({
        gmail_enabled: true,
      }),
    );
    expect(
      screen.getByLabelText('Capture from Drive folder “Athena Inbox”'),
    ).toBeDisabled();
    await waitFor(() =>
      expect(screen.getByRole('button', { name: 'Poll Gmail now' })).toBeEnabled(),
    );
    await user.click(screen.getByRole('button', { name: 'Poll Gmail now' }));
    await waitFor(() =>
      expect(api.pollCapture).toHaveBeenCalledWith({ source: 'gmail' }),
    );
    expect(
      await screen.findByText(/Capture finished — 1 new item/),
    ).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Newly captured item', level: 3 })).toBeInTheDocument();

    const inboxList = screen.getByRole('list', { name: 'Inbox items' });
    const firstInbox = within(inboxList).getAllByRole('listitem')[0];
    await user.click(within(firstInbox).getByRole('button', { name: 'Accept' }));
    await waitFor(() =>
      expect(api.updateInboxItem).toHaveBeenCalledWith('inbox-2', 'accepted'),
    );
    expect(within(firstInbox).getByText('Accepted')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Refresh briefings' }));
    await waitFor(() => expect(api.refreshBriefingItems).toHaveBeenCalled());
    expect(
      await screen.findByRole('heading', { name: 'Chapter deadline', level: 3 }),
    ).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Dismiss briefing' }));
    await waitFor(() =>
      expect(api.dismissBriefingItem).toHaveBeenCalledWith('brief-1'),
    );
    const briefingList = screen.getByRole('list', { name: 'Briefings' });
    expect(within(briefingList).getByText('Dismissed')).toBeInTheDocument();
  });
});

describe('Phase 4 composer photo attachments', () => {
  it('uploads a photo, shows a ready chip, sends image ids and clears attachments', async () => {
    const user = userEvent.setup();
    const api = new WorkspaceFakeApi('live');
    api.uploadImage = vi.fn(async () => ({
      image: {
        id: 'img-1',
        mime_type: 'image/png' as const,
        bytes: 3,
        expires_at: '2026-12-24T10:10:00.000Z',
      },
      vision_available: true,
    }));
    render(<App api={api} />);
    await openChat();

    const input = await screen.findByLabelText('Choose photos to attach');
    const photo = new File([new Uint8Array([1, 2, 3])], 'notes.png', {
      type: 'image/png',
    });
    await user.upload(input, photo);
    await waitFor(() =>
      expect(api.uploadImage).toHaveBeenCalledWith(
        new Uint8Array([9, 8, 7]),
        'image/png',
      ),
    );
    expect(await screen.findByText('notes.png')).toBeInTheDocument();
    expect(await screen.findByText('Ready')).toBeInTheDocument();

    await user.type(screen.getByLabelText('Message ATHENA'), 'What is in this photo?');
    await user.click(screen.getByRole('button', { name: 'Send message' }));
    await waitFor(() =>
      expect(api.streamMessage).toHaveBeenCalledWith(
        'conv-1',
        'What is in this photo?',
        expect.objectContaining({ imageIds: ['img-1'] }),
      ),
    );
    await waitFor(() => expect(screen.queryByText('notes.png')).not.toBeInTheDocument());
  });

  it('shows the vision hint and removes the attachment when vision is unavailable', async () => {
    const user = userEvent.setup();
    const api = new WorkspaceFakeApi('live');
    api.uploadImage = vi.fn(async () => ({
      image: {
        id: 'img-2',
        mime_type: 'image/png' as const,
        bytes: 3,
        expires_at: '2026-12-24T10:10:00.000Z',
      },
      vision_available: false,
      vision_hint: 'No enabled model supports images.',
    }));
    render(<App api={api} />);
    await openChat();

    const input = await screen.findByLabelText('Choose photos to attach');
    await user.upload(
      input,
      new File([new Uint8Array([1])], 'scan.png', { type: 'image/png' }),
    );
    expect(
      await screen.findByText('No enabled model supports images.'),
    ).toBeInTheDocument();
    expect(screen.queryByText('scan.png')).not.toBeInTheDocument();
    expect(screen.queryByText('Ready')).not.toBeInTheDocument();
  });
});

describe('Phase 4 photo attachment limits', () => {
  it('accepts at most three photos and reports skipped files', async () => {
    const user = userEvent.setup();
    const api = new WorkspaceFakeApi('live');
    render(<App api={api} />);
    await openChat();
    const input = await screen.findByLabelText('Choose photos to attach');
    const files = [1, 2, 3, 4].map(
      (index) =>
        new File([new Uint8Array([index])], `photo-${index}.png`, {
          type: 'image/png',
        }),
    );
    await user.upload(input, files);
    await waitFor(() => expect(api.uploadImage).toHaveBeenCalledTimes(3));
    expect(
      await screen.findByText('You can attach up to 3 images. Extra files were skipped.'),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Attach photos' })).toBeDisabled();
  });
});

describe('Phase 4 share target', () => {
  it('prefills the composer from shared query params and cleans the URL', async () => {
    window.history.replaceState(
      {},
      '',
      '/?title=Shared+note&text=Hello+from+share&url=https%3A%2F%2Fexample.test&keep=1',
    );
    const api = new WorkspaceFakeApi('live');
    render(<App api={api} />);
    await openChat();

    const composer = (await screen.findByLabelText(
      'Message ATHENA',
    )) as HTMLTextAreaElement;
    await waitFor(() =>
      expect(composer.value).toContain('Hello from share'),
    );
    expect(composer.value).toContain('Shared note');
    expect(composer.value).toContain('https://example.test');
    expect(window.location.search).toBe('?keep=1');
  });
});

describe('Phase 4 workspace shortcut', () => {
  it('opens the workspace view from the ?view=workspace manifest shortcut', async () => {
    window.history.replaceState({}, '', '/?view=workspace');
    const api = new WorkspaceFakeApi('live');
    render(<App api={api} />);
    expect(
      await screen.findByRole('heading', { name: 'Workspace', level: 1 }),
    ).toBeInTheDocument();
    await waitFor(() => expect(window.location.search).toBe(''));
  });
});
