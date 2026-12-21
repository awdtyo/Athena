import type { ToolApproval } from '../api/types';

interface ApprovalCardsProps {
  approvals: ToolApproval[];
  busyId?: string | null;
  actionError?: string | null;
  onApprove?: (approvalId: string) => void;
  onReject?: (approvalId: string) => void;
  onExecute?: (approvalId: string) => void;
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
      <div className="approval-args">
        <span>Exact arguments</span>
        <pre>{argumentsText}</pre>
      </div>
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
}: ApprovalCardsProps) {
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
