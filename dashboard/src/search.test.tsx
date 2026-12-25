import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { App } from './App';
import { MockAthenaApi } from './api/mockApi';
import { LiveAthenaApi } from './api/liveApi';
import { ApiError } from './api/errors';

describe('Global conversation search', () => {
  it('searches past demo conversations and jumps to the matching message', async () => {
    const user = userEvent.setup();
    const api = new MockAthenaApi({
      latencyMs: 0,
      chunkDelayMs: 0,
      now: () => new Date('2026-12-17T10:00:00.000Z'),
    });
    render(<App api={api} />);

    const nav = await screen.findByRole('navigation', { name: 'Workspace' });
    await user.click(within(nav).getByRole('button', { name: 'Search chats' }));
    expect(
      await screen.findByRole('heading', { name: 'Search', level: 1 }),
    ).toBeInTheDocument();

    await user.type(
      screen.getByRole('searchbox', { name: /search past conversations/i }),
      'decision',
    );
    const form = screen.getByRole('search');
    await user.click(within(form).getByRole('button', { name: 'Search' }));

    const result = await screen.findByRole('article', {
      name: 'Conversation result: Demo: Framing a decision',
    });
    expect(result).toHaveTextContent(/decision/i);
    expect(screen.getByText(/keyword match/i)).toBeInTheDocument();

    await user.click(within(result).getByRole('button', { name: 'Open message' }));

    await waitFor(() =>
      expect(screen.getByRole('article', { name: 'Your message' })).toHaveTextContent(
        'How could I frame a decision clearly?',
      ),
    );
    expect(screen.getByRole('article', { name: 'Your message' })).toHaveClass(
      'message--highlight',
    );
  });

  it('calls the live conversation search endpoint with scoped filters', async () => {
    const calls: Array<{ url: string; init: RequestInit }> = [];
    const payload = {
      query: 'budget',
      results: [
        {
          conversation_id: 'conv-1',
          conversation_title: 'Budget planning',
          snippet: 'User: Where is the quarterly budget spreadsheet?',
          anchor_message_id: 'msg-1',
          role_label: 'mixed',
          seq: 0,
          score: 0.51,
          created_at: '2026-01-02T10:00:00.000Z',
          updated_at: '2026-01-02T10:00:00.000Z',
        },
      ],
      total: 1,
      returned: 1,
      has_more: false,
      search_mode: 'keyword',
    };
    const fetchImpl: typeof fetch = async (input, init = {}) => {
      calls.push({
        url: typeof input === 'string' ? input : input.toString(),
        init,
      });
      return new Response(JSON.stringify(payload), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    };
    const api = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl,
    });
    const result = await api.searchConversations({
      query: ' budget ',
      limit: 3,
      spaceId: 'space-1',
      dateFrom: '2026-01-01',
    });
    expect(calls[0].url).toBe(
      'http://127.0.0.1:8000/conversations/search?query=budget&limit=3&space_id=space-1&date_from=2026-01-01',
    );
    expect(result.results[0].conversation_id).toBe('conv-1');

    const badApi = new LiveAthenaApi({
      baseUrl: 'http://127.0.0.1:8000',
      fetchImpl: async () =>
        new Response(JSON.stringify({ query: 'budget', results: 'bad' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
    });
    await expect(badApi.searchConversations({ query: 'budget' })).rejects.toBeInstanceOf(
      ApiError,
    );
  });

  it('renders mock search results with date filters', async () => {
    const api = new MockAthenaApi({
      latencyMs: 0,
      now: () => new Date('2026-12-17T10:00:00.000Z'),
    });
    const body = await api.searchConversations({
      query: 'decision',
      dateFrom: '2026-12-16',
      dateTo: '2026-12-16',
    });
    expect(body.search_mode).toBe('keyword');
    expect(body.results).toHaveLength(1);
    expect(body.results[0].conversation_id).toBe('demo-decision');
    expect(body.results[0].anchor_message_id).toBeTruthy();

    await expect(api.searchConversations({ query: '   ' })).rejects.toBeInstanceOf(
      ApiError,
    );
    await expect(
      api.searchConversations({ query: 'decision', dateFrom: 'not-a-date' }),
    ).rejects.toBeInstanceOf(ApiError);
  });
});
