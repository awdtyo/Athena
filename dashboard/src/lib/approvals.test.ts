import { describe, expect, it } from 'vitest';
import type { Message, ToolApproval } from '../api/types';
import { conversationApprovals } from './approvals';
import { NOW_ISO } from '../test/fakes';

function approval(id: string, status = 'pending'): ToolApproval {
  return {
    id,
    tool_name: 'create_task',
    tier: 'approval',
    arguments: { title: 'Synthetic' },
    summary: 'Create a synthetic task.',
    status,
    created_at: NOW_ISO,
  };
}

function messageWithApproval(
  conversationId: string,
  approvalId: string,
): Message {
  return {
    id: `message-${conversationId}`,
    conversation_id: conversationId,
    role: 'assistant',
    content: 'Working on it.',
    status: 'complete',
    created_at: NOW_ISO,
    updated_at: NOW_ISO,
    tool_calls: [
      {
        id: `call-${approvalId}`,
        conversation_id: conversationId,
        user_message_id: 'user-1',
        assistant_message_id: `message-${conversationId}`,
        tool_call_id: `tool-${approvalId}`,
        round_index: 0,
        tool_name: 'create_task',
        tier: 'approval',
        arguments: { title: 'Synthetic' },
        status: 'pending_approval',
        approval_id: approvalId,
        approval: approval(approvalId),
        created_at: NOW_ISO,
        updated_at: NOW_ISO,
      },
    ],
  };
}

describe('conversationApprovals', () => {
  it('hides approvals from other conversations and the landing view', () => {
    const approvals = [approval('a1'), approval('a2')];
    const messages = [
      messageWithApproval('conv-1', 'a1'),
      messageWithApproval('conv-2', 'a2'),
    ];

    expect(conversationApprovals(approvals, messages, 'conv-1')).toEqual([
      approvals[0],
    ]);
    expect(conversationApprovals(approvals, messages, 'conv-2')).toEqual([
      approvals[1],
    ]);
    expect(conversationApprovals(approvals, messages, null)).toEqual([]);
  });

  it('only shows actionable pending and approved cards in the dock', () => {
    const messages = [messageWithApproval('conv-1', 'pending')];
    const approvals = [
      approval('pending', 'pending'),
      approval('approved', 'approved'),
      approval('executed', 'executed'),
      approval('rejected', 'rejected'),
      approval('expired', 'expired'),
      approval('failed', 'failed'),
    ];
    const withLinks = [
      ...messages,
      ...['approved', 'executed', 'rejected', 'expired', 'failed'].map((id) =>
        messageWithApproval('conv-1', id),
      ),
    ];

    expect(
      conversationApprovals(approvals, withLinks, 'conv-1').map((item) => item.id),
    ).toEqual(['pending', 'approved']);
  });
});
