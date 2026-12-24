import type { ChatToolCall } from '../api/types';
import { toolCallLabel, toolStatusLabel } from '../lib/activity';

export function ActivityChip({ call }: { call: ChatToolCall }) {
  return (
    <li
      className={`tool-activity-chip tool-activity-chip--${call.status}`}
      title={call.tool_name}
    >
      <span className="tool-activity-dot" aria-hidden="true" />
      <span className="tool-activity-name">
        <strong>{toolCallLabel(call)}</strong>
      </span>
      <span className="tool-activity-status">{toolStatusLabel(call.status)}</span>
      {call.summary && <span className="tool-activity-summary">{call.summary}</span>}
      {call.error_code && <span className="tool-activity-error">{call.error_code}</span>}
    </li>
  );
}

export function ActivityChipList({ calls }: { calls: ChatToolCall[] }) {
  if (calls.length === 0) {
    return null;
  }
  return (
    <ul className="tool-activity" aria-label="Tool activity">
      {calls.map((call) => (
        <ActivityChip key={call.id} call={call} />
      ))}
    </ul>
  );
}
