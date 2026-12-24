import type { Message, ToolApproval } from '../api/types';

const ACTIONABLE_STATUSES = new Set(['pending', 'approved']);

/**
 * Return only the actionable approvals that belong to the active conversation.
 *
 * Approvals are stored globally on the backend, but they should only appear in
 * the composer dock of the conversation whose tool call requested them. The
 * message tool calls carry the approval link, so switching conversations hides
 * unrelated approval cards instead of blocking the chat view.
 */
export function conversationApprovals(
  approvals: ToolApproval[],
  messages: Message[],
  conversationId: string | null,
): ToolApproval[] {
  if (!conversationId || approvals.length === 0) {
    return [];
  }
  const linkedIds = new Set<string>();
  for (const message of messages) {
    for (const call of message.tool_calls ?? []) {
      if (call.conversation_id && call.conversation_id !== conversationId) {
        continue;
      }
      if (call.approval_id) {
        linkedIds.add(call.approval_id);
      }
      if (call.approval?.id) {
        linkedIds.add(call.approval.id);
      }
    }
  }
  if (linkedIds.size === 0) {
    return [];
  }
  return approvals.filter(
    (approval) =>
      linkedIds.has(approval.id) && ACTIONABLE_STATUSES.has(approval.status),
  );
}
