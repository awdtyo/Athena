import { describe, expect, it, vi } from 'vitest';
import { LiveAthenaApi } from './liveApi';
import { MockAthenaApi } from './mockApi';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

function createFetch(handler: (url: string, init: RequestInit) => Response) {
  const calls: Array<{ url: string; init: RequestInit }> = [];
  const fetchImpl: typeof fetch = async (input, init = {}) => {
    const url =
      typeof input === 'string'
        ? input
        : input instanceof URL
          ? input.toString()
          : input.url;
    calls.push({ url, init });
    return handler(url, init);
  };
  return { fetchImpl, calls };
}

const space = {
  id: 'space-1',
  name: 'Thesis',
  instructions: 'Keep answers concise.',
  created_at: '2026-12-24T10:00:00.000Z',
  updated_at: '2026-12-24T10:00:00.000Z',
};

const captureStatus = {
  enabled: { gmail_enabled: false, drive_enabled: true },
  gmail_available: true,
  drive_available: false,
  gmail_label: 'athena',
  drive_folder: 'Athena Inbox',
  min_poll_interval_seconds: 300,
  auto_accept: false,
};

const inboxItem = {
  id: 'inbox-1',
  source: 'gmail',
  space_id: null,
  title: 'Synthetic item',
  summary: 'Short summary',
  status: 'new',
  created_at: '2026-12-24T10:00:00.000Z',
  updated_at: '2026-12-24T10:00:00.000Z',
};

const briefingItem = {
  id: 'brief-1',
  kind: 'task_deadline',
  ref_id: 'task-1',
  title: 'Task due tomorrow',
  body: 'Finish the chapter.',
  due_at: '2026-12-25T18:00:00.000Z',
  deliver_at: '2026-12-24T18:00:00.000Z',
  status: 'pending',
  created_at: '2026-12-24T10:00:00.000Z',
  delivered_at: null,
};

describe('LiveAthenaApi Phase 4 workspace', () => {
  it('manages spaces, conversation binding and active space UI state', async () => {
    let storedActiveSpace: string | null = 'space-1';
    const { fetchImpl, calls } = createFetch((url, init) => {
      const method = init.method ?? 'GET';
      if (url.endsWith('/spaces') && method === 'GET') {
        return jsonResponse({ spaces: [space] });
      }
      if (url.endsWith('/spaces') && method === 'POST') {
        return jsonResponse({ space: { ...space, id: 'space-2', name: 'Lab' } });
      }
      if (url.endsWith('/spaces/space-1') && method === 'PATCH') {
        return jsonResponse({ space: { ...space, name: 'Thesis v2' } });
      }
      if (url.endsWith('/spaces/space-1') && method === 'DELETE') {
        return jsonResponse({ deleted: true, id: 'space-1' });
      }
      if (url.endsWith('/conversations/conv-1/space')) {
        return jsonResponse({
          conversation: {
            id: 'conv-1',
            title: 'Chat',
            override_model_key: null,
            space_id: 'space-1',
            created_at: space.created_at,
            updated_at: space.updated_at,
          },
        });
      }
      if (url.endsWith('/ui/state') && method === 'GET') {
        return jsonResponse({
          last_conversation_id: null,
          scroll_offsets: {},
          active_space_id: storedActiveSpace,
        });
      }
      if (url.endsWith('/ui/state') && method === 'PUT') {
        storedActiveSpace = JSON.parse(String(init.body)).active_space_id ?? null;
        return jsonResponse({
          last_conversation_id: null,
          scroll_offsets: {},
          active_space_id: storedActiveSpace,
        });
      }
      throw new Error(`Unexpected request ${method} ${url}`);
    });
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    expect((await api.listSpaces())[0].name).toBe('Thesis');
    expect(
      (await api.createSpace({ name: 'Lab', instructions: 'Be brief' })).name,
    ).toBe('Lab');
    expect((await api.updateSpace('space-1', { name: 'Thesis v2' })).name).toBe(
      'Thesis v2',
    );
    expect(await api.deleteSpace('space-1')).toEqual({ deleted: true, id: 'space-1' });
    expect(
      (await api.setConversationSpace('conv-1', 'space-1')).space_id,
    ).toBe('space-1');
    expect((await api.getUiState()).active_space_id).toBe('space-1');
    expect(
      (await api.saveUiState({ last_conversation_id: null, scroll_offsets: {}, active_space_id: null }))
        .active_space_id,
    ).toBeNull();

    expect(calls[0].url).toBe('http://127.0.0.1:8000/spaces');
    expect(JSON.parse(String(calls[1].init.body))).toEqual({
      name: 'Lab',
      instructions: 'Be brief',
    });
    expect(JSON.parse(String(calls[4].init.body))).toEqual({ space_id: 'space-1' });
    expect(JSON.parse(String(calls[6].init.body))).toMatchObject({
      active_space_id: null,
    });
  });

  it('handles capture, inbox, briefings and raw image upload', async () => {
    const { fetchImpl, calls } = createFetch((url, init) => {
      const method = init.method ?? 'GET';
      if (url.endsWith('/capture/status')) {
        return jsonResponse(captureStatus);
      }
      if (url.endsWith('/capture/settings')) {
        return jsonResponse(captureStatus);
      }
      if (url.endsWith('/capture/poll')) {
        return jsonResponse({
          captured: 1,
          sources: [{ source: 'gmail', enabled: true, captured: 1, skipped: 0 }],
        });
      }
      if (url.includes('/capture/inbox?')) {
        return jsonResponse({ items: [inboxItem], total: 1, limit: 50, offset: 0 });
      }
      if (url.endsWith('/capture/inbox/inbox-1')) {
        return jsonResponse({ item: { ...inboxItem, status: 'accepted' } });
      }
      if (url.endsWith('/briefings?status=pending')) {
        return jsonResponse({ briefings: [briefingItem], total: 1, limit: 100, offset: 0 });
      }
      if (url.endsWith('/briefings/refresh')) {
        return jsonResponse({ enabled: true, generated_tasks: 1 });
      }
      if (url.endsWith('/briefings/brief-1/dismiss')) {
        return jsonResponse({ briefing: { ...briefingItem, status: 'dismissed' } });
      }
      if (url.endsWith('/images') && method === 'POST') {
        return jsonResponse({
          image: {
            id: 'img-1',
            mime_type: 'image/png',
            bytes: 3,
            expires_at: '2026-12-24T10:10:00.000Z',
          },
          vision_available: true,
        });
      }
      throw new Error(`Unexpected request ${method} ${url}`);
    });
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });

    expect((await api.getCaptureStatus()).auto_accept).toBe(false);
    expect(
      await api.updateCaptureSettings({ gmail_enabled: true }),
    ).toMatchObject({ enabled: { gmail_enabled: false, drive_enabled: true } });
    expect((await api.pollCapture({ source: 'gmail' })).captured).toBe(1);
    expect((await api.listInbox({ status: 'new', source: 'gmail', limit: 10 })).items[0].id).toBe(
      'inbox-1',
    );
    expect((await api.updateInboxItem('inbox-1', 'accepted')).status).toBe('accepted');
    expect((await api.listBriefingItems({ status: 'pending' })).briefings[0].id).toBe(
      'brief-1',
    );
    expect(await api.refreshBriefingItems()).toMatchObject({ generated_tasks: 1 });
    expect((await api.dismissBriefingItem('brief-1')).status).toBe('dismissed');
    const uploaded = await api.uploadImage(new Uint8Array([1, 2, 3]), 'image/png');
    expect(uploaded).toMatchObject({ vision_available: true, image: { id: 'img-1' } });

    const inboxCall = calls.find((call) => call.url.includes('/capture/inbox?'));
    expect(inboxCall?.url).toBe(
      'http://127.0.0.1:8000/capture/inbox?status=new&source=gmail&limit=10',
    );
    const imageCall = calls[calls.length - 1];
    expect(imageCall.url).toBe('http://127.0.0.1:8000/images');
    expect(imageCall.init.method).toBe('POST');
    expect(new Headers(imageCall.init.headers).get('Content-Type')).toBe('image/png');
    expect(new Uint8Array(imageCall.init.body as ArrayBuffer)).toEqual(
      new Uint8Array([1, 2, 3]),
    );
  });
});

describe('MockAthenaApi Phase 4 workspace', () => {
  it('supports spaces, active space defaults, capture, inbox and briefings offline', async () => {
    const api = new MockAthenaApi({
      latencyMs: 0,
      chunkDelayMs: 0,
      now: () => new Date('2026-12-24T10:00:00.000Z'),
    });
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockRejectedValue(new Error('Demo mode must not contact the network'));

    const created = await api.createSpace({
      name: 'Thesis',
      instructions: 'Keep it concise',
    });
    expect((await api.listSpaces()).map((item) => item.id)).toContain(created.id);
    const renamed = await api.updateSpace(created.id, { name: 'Thesis v2' });
    expect(renamed.name).toBe('Thesis v2');

    await api.saveUiState({
      last_conversation_id: null,
      scroll_offsets: {},
      active_space_id: created.id,
    });
    const inherited = await api.createConversation('Inherited space');
    expect(inherited.space_id).toBe(created.id);
    const cleared = await api.createConversation('Global chat', { spaceId: null });
    expect(cleared.space_id).toBeNull();
    expect((await api.setConversationSpace(cleared.id, created.id)).space_id).toBe(
      created.id,
    );

    const status = await api.getCaptureStatus();
    expect(status.auto_accept).toBe(false);
    await expect(api.pollCapture({ source: 'gmail' })).rejects.toMatchObject({
      status: 409,
      code: 'capture_disabled',
    });
    await api.updateCaptureSettings({ gmail_enabled: true });
    expect((await api.pollCapture({ source: 'gmail' })).captured).toBe(1);
    const inbox = await api.listInbox({ status: 'new' });
    expect(inbox.total).toBe(1);
    expect((await api.updateInboxItem(inbox.items[0].id, 'accepted')).status).toBe(
      'accepted',
    );

    expect((await api.listBriefingItems()).briefings).toEqual([]);
    await expect(api.dismissBriefingItem('missing')).rejects.toMatchObject({ status: 404 });

    const uploaded = await api.uploadImage(new Uint8Array([1, 2, 3]), 'image/png');
    expect(uploaded.vision_available).toBe(false);
    expect(uploaded.vision_hint).toContain('vision');
    await expect(
      api.uploadImage(new Uint8Array([1]), 'image/gif'),
    ).rejects.toMatchObject({ status: 422, code: 'unsupported_image_type' });

    const conversation = await api.createConversation('Images');
    await expect(
      api.streamMessage(conversation.id, 'Describe this', {
        onEvent: () => undefined,
        imageIds: ['img-1'],
      }),
    ).rejects.toMatchObject({ status: 422, code: 'vision_not_available' });
    await expect(
      api.streamMessage(conversation.id, 'Too many', {
        onEvent: () => undefined,
        imageIds: ['1', '2', '3', '4'],
      }),
    ).rejects.toMatchObject({ status: 422, code: 'too_many_images' });

    await api.deleteSpace(created.id);
    expect(await api.listSpaces()).toEqual([]);
    expect((await api.getUiState()).active_space_id).toBeNull();
    expect(fetchSpy).not.toHaveBeenCalled();
    fetchSpy.mockRestore();
  });
});
