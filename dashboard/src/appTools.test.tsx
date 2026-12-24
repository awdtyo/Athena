import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { App } from './App';
import { ApiError } from './api/errors';
import type { ChatToolCall, ChatToolSource, ChatStreamEvent, ToolApproval } from './api/types';
import {
  NOW_ISO,
  FakeAthenaApi,
  fakeAssistantMessage,
  fakeConversation,
  fakeToolApproval,
  fakeToolSource,
} from './test/fakes';

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  localStorage.clear();
});

function approvalCard(approval: ToolApproval) {
  return screen.findByRole('article', {
    name: `Approval for ${approval.tool_name}`,
  });
}

async function openChatLanding() {
  const nav = await screen.findByRole('navigation', { name: 'Workspace' });
  fireEvent.click(within(nav).getByRole('button', { name: 'Chat' }));
  return screen.findByRole('heading', { name: 'A quiet space to think.' });
}

async function openConversationWithApproval(
  api: FakeAthenaApi,
  approval: ToolApproval,
) {
  const conversation = {
    ...fakeConversation,
    id: 'conv-approval',
    title: 'Approval thread',
  };
  api.listConversations.mockResolvedValue([conversation]);
  api.getMessages.mockResolvedValue({
    conversation,
    messages: [
      {
        ...fakeAssistantMessage,
        id: 'assistant-approval',
        conversation_id: 'conv-approval',
        tool_calls: [
          {
            id: 'call-approval',
            conversation_id: 'conv-approval',
            user_message_id: 'user-1',
            assistant_message_id: 'assistant-approval',
            tool_call_id: 'tool-approval',
            round_index: 0,
            tool_name: approval.tool_name,
            tier: approval.tier,
            arguments: approval.arguments,
            status: 'pending_approval',
            approval_id: approval.id,
            approval,
            created_at: NOW_ISO,
            updated_at: NOW_ISO,
          },
        ],
      },
    ],
  });
  render(<App api={api} />);
  const button = await screen.findByRole('button', { name: /Approval thread/ });
  fireEvent.click(button);
}


describe('chat tools dashboard UI', () => {
  it('toggles tools in component state only and sends tools_enabled false', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    let sentToolsEnabled: boolean | undefined;
    api.streamMessage.mockImplementation(
      async (conversationId, _content, options) => {
        sentToolsEnabled = options.toolsEnabled;
        options.onEvent?.({
          type: 'start',
          conversation_id: conversationId,
          user_message_id: 'user-1',
          assistant_message_id: 'assistant-1',
        });
        options.onEvent?.({ type: 'delta', text: 'Synthetic reply.' });
        options.onEvent?.({
          type: 'done',
          conversation_id: conversationId,
          user_message_id: 'user-1',
          assistant_message: {
            ...fakeAssistantMessage,
            id: 'assistant-1',
            conversation_id: conversationId,
            content: 'Synthetic reply.',
          },
        });
      },
    );
    render(<App api={api} />);
    await openChatLanding();

    const toggle = await screen.findByLabelText('Tools');
    expect(toggle).toBeChecked();
    const storageAfterMount = Object.keys(localStorage).sort();
    const themeAfterMount = localStorage.getItem('athena.theme');
    await user.click(toggle);
    expect(toggle).not.toBeChecked();
    expect(Object.keys(localStorage).sort()).toEqual(storageAfterMount);
    expect(localStorage.getItem('athena.theme')).toBe(themeAfterMount);

    await user.type(screen.getByLabelText('Message ATHENA'), 'Hello without tools');
    await user.click(screen.getByRole('button', { name: 'Send message' }));
    await screen.findByText('Synthetic reply.');
    expect(sentToolsEnabled).toBe(false);
  });

  it('shows tool activity chips, safe sources links and notices without HTML', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    const unsafeSource: ChatToolSource = {
      id: 'source-unsafe',
      title: 'Unsafe source',
      url: 'javascript:alert(1)',
    };
    const toolCall: ChatToolCall = {
      id: 'tool-call-1',
      conversation_id: 'conversation-1',
      user_message_id: 'user-1',
      assistant_message_id: 'assistant-1',
      tool_call_id: 'call-1',
      round_index: 0,
      tool_name: 'web_search',
      tier: 'approval',
      arguments: { query: 'synthetic query' },
      status: 'completed',
      result: { results: [] },
      summary: 'Found synthetic results.',
      error_code: null,
      approval_id: null,
      sources: [fakeToolSource],
      created_at: NOW_ISO,
      updated_at: NOW_ISO,
    };
    api.streamMessage.mockImplementation(
      async (conversationId, _content, options) => {
        const send = (event: ChatStreamEvent) => options.onEvent?.(event);
        send({
          type: 'start',
          conversation_id: conversationId,
          user_message_id: 'user-1',
          assistant_message_id: 'assistant-1',
        });
        send({
          type: 'tool_started',
          conversation_id: conversationId,
          assistant_message_id: 'assistant-1',
          tool_call_id: 'call-1',
          tool_name: 'web_search',
        });
        send({
          type: 'tool_finished',
          conversation_id: conversationId,
          assistant_message_id: 'assistant-1',
          tool_call_id: 'call-1',
          tool_name: 'web_search',
          status: 'completed',
          summary: 'Found synthetic results.',
        });
        send({ type: 'delta', text: 'Here is a synthesized answer.' });
        send({
          type: 'sources',
          conversation_id: conversationId,
          assistant_message_id: 'assistant-1',
          sources: [fakeToolSource, unsafeSource],
        });
        send({
          type: 'done',
          conversation_id: conversationId,
          user_message_id: 'user-1',
          assistant_message: {
            ...fakeAssistantMessage,
            id: 'assistant-1',
            conversation_id: conversationId,
            content: 'Here is a synthesized answer.',
            tool_calls: [
              {
                ...toolCall,
                conversation_id: conversationId,
                assistant_message_id: 'assistant-1',
              },
            ],
            sources: [fakeToolSource, unsafeSource],
          },
        });
      },
    );
    render(<App api={api} />);
    await openChatLanding();

    await user.type(screen.getByLabelText('Message ATHENA'), 'Find synthetic facts');
    await user.click(screen.getByRole('button', { name: 'Send message' }));

    await screen.findByText('Here is a synthesized answer.');
    expect(screen.getByLabelText('Tool activity')).toHaveTextContent('web_search');
    expect(screen.getByLabelText('Tool activity')).toHaveTextContent('done');
    expect(screen.getByText('Found synthetic results.')).toBeInTheDocument();

    const safeLink = screen.getByRole('link', {
      name: 'Synthetic source page',
    });
    expect(safeLink).toHaveAttribute('href', fakeToolSource.url);
    expect(safeLink).toHaveAttribute('target', '_blank');
    expect(safeLink).toHaveAttribute('rel', 'noopener noreferrer');
    expect(
      screen.queryByRole('link', { name: 'Unsafe source' }),
    ).not.toBeInTheDocument();
    expect(screen.getByText('Unsafe source')).toBeInTheDocument();
  });

  it('renders exact approval arguments and runs approve then execute actions', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    let approvals: ToolApproval[] = [{ ...fakeToolApproval }];
    api.listToolApprovals.mockImplementation(async () => ({
      approvals: approvals.map((item) => ({ ...item })),
      total: approvals.length,
    }));
    api.approveToolApproval.mockImplementation(async (approvalId) => {
      approvals = approvals.map((item) =>
        item.id === approvalId
          ? {
              ...item,
              status: 'approved',
              decided_at: NOW_ISO,
            }
          : item,
      );
      return { approval: approvals[0] };
    });
    api.executeToolApproval.mockImplementation(async (approvalId) => {
      approvals = approvals.map((item) =>
        item.id === approvalId
          ? {
              ...item,
              status: 'executed',
              executed_at: NOW_ISO,
            }
          : item,
      );
      return { approval: approvals[0], result: { synthetic: true } };
    });

    await openConversationWithApproval(api, fakeToolApproval);
    const card = await approvalCard(fakeToolApproval);
    expect(card).toHaveTextContent('Pending approval');
    expect(card).toHaveTextContent('Create task: Synthetic approval task');
    expect(card).toHaveTextContent('"title": "Synthetic approval task"');

    await user.click(screen.getByRole('button', { name: 'Approve' }));
    const executeButton = await screen.findByRole('button', {
      name: 'Execute approved action',
    });
    expect(api.approveToolApproval).toHaveBeenCalledWith('approval-1');
    await screen.findByText('Approved');

    await user.click(executeButton);
    expect(api.executeToolApproval).toHaveBeenCalledWith('approval-1');
    await waitFor(() => {
      expect(
        screen.queryByRole('article', { name: 'Approval for create_task' }),
      ).not.toBeInTheDocument();
    });
  });

  it('rejects an approval and displays action errors', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    const approvals: ToolApproval[] = [{ ...fakeToolApproval }];
    api.listToolApprovals.mockImplementation(async () => ({
      approvals: approvals.map((item) => ({ ...item })),
      total: approvals.length,
    }));
    api.approveToolApproval.mockRejectedValue(
      new ApiError({
        status: 502,
        code: 'tool_approval_failed',
        message: 'Synthetic approval action failed.',
      }),
    );
    api.rejectToolApproval.mockImplementation(async (approvalId: string) => {
      const updated: ToolApproval = {
        ...approvals[0],
        id: approvalId,
        status: 'rejected',
        decided_at: NOW_ISO,
      };
      approvals[0] = updated;
      return { approval: updated };
    });

    await openConversationWithApproval(api, fakeToolApproval);
    await approvalCard(fakeToolApproval);

    await user.click(screen.getByRole('button', { name: 'Approve' }));
    expect(
      await screen.findByRole('alert'),
    ).toHaveTextContent('Synthetic approval action failed.');

    await user.click(screen.getByRole('button', { name: 'Reject' }));
    expect(api.rejectToolApproval).toHaveBeenCalledWith('approval-1');
    await waitFor(() => {
      expect(
        screen.queryByRole('article', { name: 'Approval for create_task' }),
      ).not.toBeInTheDocument();
    });
  });

  it('shows the read-only tool policy and its load error with refresh recovery', async () => {
    const user = userEvent.setup();
    const api = new FakeAthenaApi('live');
    api.getToolPolicy.mockRejectedValueOnce(
      new ApiError({
        status: 502,
        code: 'internal_error',
        message: 'Synthetic policy unavailable.',
      }),
    );

    render(<App api={api} />);
    await openChatLanding();
    await user.click(screen.getByRole('button', { name: 'Intelligence' }));
    expect(
      await screen.findByRole('heading', { name: 'Tool policy' }),
    ).toBeInTheDocument();
    expect(await screen.findByText(/Synthetic policy unavailable\./)).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Refresh policy' }));
    expect(await screen.findByText(/Asia\/Kolkata/)).toBeInTheDocument();
    expect(
      screen.getByText(/read_webpage, web_research, web_search/),
    ).toBeInTheDocument();
    expect(screen.getByText('8000')).toBeInTheDocument();
    await waitFor(() => {
      expect(api.getToolPolicy).toHaveBeenCalledTimes(2);
    });
  });
});
