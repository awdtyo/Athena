import { useEffect, useRef } from 'react';
import type { ToolApproval } from '../api/types';

const APPROVAL_AUTO_EXPIRE_MS = 30_000;

const AUTO_EXPIRE_STATUSES = new Set(['pending', 'failed', 'expired']);

function shouldAutoExpire(approval: ToolApproval): boolean {
  return AUTO_EXPIRE_STATUSES.has(approval.status);
}

interface ApprovalCardsProps {
  approvals: ToolApproval[];
  busyId?: string | null;
  actionError?: string | null;
  onApprove?: (approvalId: string) => void;
  onReject?: (approvalId: string) => void;
  onExecute?: (approvalId: string) => void;
  onExpire?: (approvalId: string) => void;
}

function statusLabel(status: string): string {
  switch (status) {
    case 'pending':
      return 'Pending approval';
    case 'approved':
      return 'Approved';
    case 'rejected':
      return 'Rejected';
    case 'executed':
      return 'Executed';
    case 'failed':
      return 'Failed';
    case 'expired':
      return 'Expired';
    default:
      return status;
  }
}

interface PreviewField {
  label: string;
  value: string;
}

function previewValue(value: unknown): string {
  if (value === undefined || value === null) return '(none)';
  if (Array.isArray(value)) return value.map(previewValue).join(', ');
  if (typeof value === 'string') return value;
  if (typeof value === 'number' || typeof value === 'boolean') {
    return String(value);
  }
  try {
    return JSON.stringify(value);
  } catch {
    return String(value);
  }
}

function contentPreview(value: unknown, limit = 400): string {
  const text = previewValue(value);
  return text.length > limit ? `${text.slice(0, limit)}…` : text;
}

function googleApprovalPreview(approval: ToolApproval): PreviewField[] {
  const args = approval.arguments ?? {};
  const tool = approval.tool_name;
  const fields: PreviewField[] = [];

  if (
    tool === 'google_gmail_create_draft' ||
    tool === 'google_gmail_send_message'
  ) {
    fields.push(
      { label: 'To', value: previewValue(args.to ?? args.recipients) },
      { label: 'Cc', value: previewValue(args.cc) },
      { label: 'Bcc', value: previewValue(args.bcc) },
      { label: 'Subject', value: previewValue(args.subject) },
      { label: 'Body', value: previewValue(args.body ?? args.content) },
    );
    return fields;
  }

  if (
    tool === 'google_calendar_create_event' ||
    tool === 'google_calendar_update_event'
  ) {
    fields.push(
      { label: 'Title', value: previewValue(args.summary) },
      { label: 'Start', value: previewValue(args.start) },
      { label: 'End', value: previewValue(args.end) },
      {
        label: 'Timezone',
        value: approval.timezone ?? previewValue(args.timezone),
      },
      { label: 'Attendees', value: previewValue(args.attendees) },
      { label: 'Location', value: previewValue(args.location) },
    );
    if (args.description !== undefined) {
      fields.push({ label: 'Description', value: previewValue(args.description) });
    }
    return fields;
  }

  if (tool === 'google_calendar_delete_event') {
    fields.push(
      { label: 'Calendar', value: previewValue(args.calendar_id) },
      { label: 'Event ID', value: previewValue(args.event_id) },
      { label: 'Summary', value: previewValue(args.summary) },
    );
    return fields;
  }

  if (
    tool === 'google_tasks_create_task' ||
    tool === 'google_tasks_update_task' ||
    tool === 'google_tasks_complete_task' ||
    tool === 'google_tasks_delete_task'
  ) {
    fields.push(
      { label: 'Title', value: previewValue(args.title) },
      { label: 'Due', value: previewValue(args.due) },
      { label: 'List', value: previewValue(args.tasklist_id ?? args.list) },
      { label: 'Notes', value: previewValue(args.notes) },
    );
    return fields;
  }

  if (
    tool === 'google_drive_create_text_file' ||
    tool === 'google_drive_create_google_doc'
  ) {
    fields.push(
      { label: 'Name', value: previewValue(args.name) },
      { label: 'Destination', value: previewValue(args.parent_id) },
      { label: 'Content preview', value: contentPreview(args.content) },
    );
    return fields;
  }

  if (tool === 'google_docs_update_document') {
    fields.push(
      { label: 'Document', value: previewValue(args.document_id) },
      { label: 'Mode', value: previewValue(args.mode) },
      { label: 'Content preview', value: contentPreview(args.content) },
    );
    return fields;
  }

  if (tool === 'google_drive_move_file') {
    fields.push(
      { label: 'File', value: previewValue(args.file_id) },
      { label: 'Destination folder', value: previewValue(args.folder_id) },
    );
    return fields;
  }

  if (tool === 'google_drive_delete_file') {
    fields.push(
      { label: 'File', value: previewValue(args.file_id) },
      {
        label: 'Warning',
        value: 'Deleting this Google Drive file is permanent.',
      },
    );
    return fields;
  }

  const sensitive = new Set(['body', 'content', 'html']);
  for (const [key, value] of Object.entries(args)) {
    if (sensitive.has(key)) continue;
    fields.push({ label: key, value: previewValue(value) });
  }
  return fields;
}

function ApprovalCard({
  approval,
  busy,
  onApprove,
  onReject,
  onExecute,
}: {
  approval: ToolApproval;
  busy: boolean;
  onApprove?: (approvalId: string) => void;
  onReject?: (approvalId: string) => void;
  onExecute?: (approvalId: string) => void;
}) {
  const canDecide = approval.status === 'pending';
  const canExecute = approval.status === 'approved';
  const argumentsText = JSON.stringify(approval.arguments, null, 2);
  const isGoogleApproval =
    approval.tool_name.startsWith('google_') && approval.tier === 'approval';

  return (
    <article className="approval-card" aria-label={`Approval for ${approval.tool_name}`}>
      <header className="approval-card-head">
        <div>
          <span className="approval-card-kicker">Tool approval</span>
          <h3>{approval.tool_name}</h3>
        </div>
        <span className={`approval-status approval-status--${approval.status}`}>
          {statusLabel(approval.status)}
        </span>
      </header>
      <p className="approval-summary">{approval.summary}</p>
      {isGoogleApproval ? (
        <>
          {approval.tainted && (
            <p className="approval-taint-warning" role="alert">
              Proposed after reading external content. Check the details
              carefully.
            </p>
          )}
          {approval.details_redacted && (
            <p className="approval-loading">Loading full details…</p>
          )}
          <div className="approval-preview" aria-label="Action preview">
            {googleApprovalPreview(approval).map((field) => (
              <div className="approval-preview-row" key={field.label}>
                <span className="approval-preview-label">{field.label}</span>
                <span className="approval-preview-value">{field.value}</span>
              </div>
            ))}
          </div>
        </>
      ) : (
        <div className="approval-args">
          <span>Exact arguments</span>
          <pre>{argumentsText}</pre>
        </div>
      )}
      {approval.error_code && (
        <p className="approval-error">Error code: {approval.error_code}</p>
      )}
      {(canDecide || canExecute) && (
        <div className="approval-actions">
          {canDecide && onApprove && (
            <button
              type="button"
              className="button button--small button--primary"
              onClick={() => onApprove(approval.id)}
              disabled={busy}
            >
              Approve
            </button>
          )}
          {canExecute && onExecute && (
            <button
              type="button"
              className="button button--small button--primary"
              onClick={() => onExecute(approval.id)}
              disabled={busy}
            >
              Execute approved action
            </button>
          )}
          {(canDecide || canExecute) && onReject && (
            <button
              type="button"
              className="button button--small"
              onClick={() => onReject(approval.id)}
              disabled={busy}
            >
              Reject
            </button>
          )}
        </div>
      )}
    </article>
  );
}

export function ApprovalCards({
  approvals,
  busyId = null,
  actionError = null,
  onApprove,
  onReject,
  onExecute,
  onExpire,
}: ApprovalCardsProps) {
  const expireTimersRef = useRef<Map<string, ReturnType<typeof setTimeout>>>(
    new Map(),
  );
  const onExpireRef = useRef(onExpire);

  useEffect(() => {
    onExpireRef.current = onExpire;
  }, [onExpire]);

  useEffect(() => {
    const timers = expireTimersRef.current;
    const autoExpireIds = new Set(
      approvals
        .filter(
          (approval) =>
            shouldAutoExpire(approval) && approval.id !== busyId,
        )
        .map((approval) => approval.id),
    );

    for (const approval of approvals) {
      if (
        !shouldAutoExpire(approval) ||
        approval.id === busyId ||
        timers.has(approval.id)
      ) {
        continue;
      }
      const timer = setTimeout(() => {
        timers.delete(approval.id);
        onExpireRef.current?.(approval.id);
      }, APPROVAL_AUTO_EXPIRE_MS);
      timers.set(approval.id, timer);
    }

    for (const [id, timer] of timers) {
      if (!autoExpireIds.has(id)) {
        clearTimeout(timer);
        timers.delete(id);
      }
    }
  }, [approvals, busyId]);

  useEffect(
    () => () => {
      expireTimersRef.current.forEach((timer) => clearTimeout(timer));
      expireTimersRef.current.clear();
    },
    [],
  );

  if (approvals.length === 0 && !actionError) {
    return null;
  }
  return (
    <section className="approval-panel" aria-label="Tool approval requests">
      {actionError && (
        <p className="approval-panel-error" role="alert">
          {actionError}
        </p>
      )}
      {approvals.map((approval) => (
        <ApprovalCard
          key={approval.id}
          approval={approval}
          busy={busyId === approval.id}
          onApprove={onApprove}
          onReject={onReject}
          onExecute={onExecute}
        />
      ))}
    </section>
  );
}
