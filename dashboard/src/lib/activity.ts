import type { ChatToolCall } from '../api/types';

export function googleActivityLabel(toolName: string): string {
  if (toolName.startsWith('google_gmail_search')) return 'Searching Gmail';
  if (toolName.startsWith('google_gmail_read')) return 'Reading Gmail';
  if (toolName.startsWith('google_calendar_find_conflicts')) {
    return 'Checking Calendar conflicts';
  }
  if (toolName.startsWith('google_calendar_')) return 'Checking Calendar';
  if (toolName.startsWith('google_classroom_')) return 'Checking Classroom';
  if (toolName.startsWith('google_drive_search')) return 'Searching Drive';
  if (toolName.startsWith('google_drive_read')) return 'Reading Drive files';
  if (toolName.startsWith('google_drive_')) return 'Checking Drive';
  if (toolName.startsWith('google_tasks_')) return 'Checking Google Tasks';
  return 'Using Google';
}

export function toolStatusLabel(status: string): string {
  switch (status) {
    case 'pending_approval':
      return 'awaiting approval';
    case 'running':
      return 'running';
    case 'completed':
      return 'done';
    case 'rejected':
      return 'rejected';
    case 'executed':
      return 'executed';
    default:
      return status;
  }
}

export function toolCallLabel(call: ChatToolCall): string {
  if (call.label) {
    return call.label;
  }
  return call.tool_name.startsWith('google_')
    ? googleActivityLabel(call.tool_name)
    : call.tool_name;
}
