import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApprovalCards } from './ApprovalCards';
import type { ToolApproval } from '../api/types';
import { NOW_ISO } from '../test/fakes';

const gmailSend: ToolApproval = {
  id: 'approval-gmail-1',
  tool_name: 'google_gmail_send_message',
  tier: 'approval',
  arguments: {
    to: 'friend@example.test',
    cc: ['cc@example.test'],
    subject: 'Synthetic report',
    body: 'Full body text with a secret marker.',
  },
  summary: 'Email to friend@example.test with subject Synthetic report.',
  status: 'pending',
  created_at: NOW_ISO,
  tainted: true,
};

const calendarCreate: ToolApproval = {
  id: 'approval-calendar-1',
  tool_name: 'google_calendar_create_event',
  tier: 'approval',
  arguments: {
    summary: 'Synthetic exam',
    start: '2026-12-23T09:00:00+05:30',
    end: '2026-12-23T10:00:00+05:30',
    attendees: ['student@example.test'],
    location: 'Room 12',
  },
  summary: 'Calendar event Synthetic exam.',
  status: 'pending',
  created_at: NOW_ISO,
  timezone: 'Asia/Karachi',
};

const redactedDraft: ToolApproval = {
  ...gmailSend,
  id: 'approval-gmail-2',
  tool_name: 'google_gmail_create_draft',
  details_redacted: true,
  arguments: {
    to: 'friend@example.test',
    subject: 'Synthetic draft',
  },
};

const approvedGmail: ToolApproval = {
  ...gmailSend,
  id: 'approval-gmail-approved',
  status: 'approved',
  decided_at: NOW_ISO,
};

afterEach(() => {
  vi.useRealTimers();
});

describe('ApprovalCards auto expiry', () => {
  it('requests expiry for a pending approval after 30 seconds', () => {
    vi.useFakeTimers();
    const onExpire = vi.fn();

    render(<ApprovalCards approvals={[gmailSend]} onExpire={onExpire} />);
    expect(screen.getByText('Pending approval')).toBeInTheDocument();

    vi.advanceTimersByTime(29_999);
    expect(onExpire).not.toHaveBeenCalled();

    vi.advanceTimersByTime(1);
    expect(onExpire).toHaveBeenCalledWith('approval-gmail-1');
  });

  it('does not expire an approved approval waiting for execution', () => {
    vi.useFakeTimers();
    const onExpire = vi.fn();

    render(
      <ApprovalCards approvals={[approvedGmail]} onExpire={onExpire} />,
    );
    expect(screen.getByText('Approved')).toBeInTheDocument();

    vi.advanceTimersByTime(120_000);
    expect(onExpire).not.toHaveBeenCalled();
    expect(screen.getByText('Approved')).toBeInTheDocument();
  });
});

describe('ApprovalCards Google previews', () => {
  it('renders a readable Gmail send preview with the taint warning', () => {
    render(<ApprovalCards approvals={[gmailSend]} />);

    expect(
      screen.getByText(
        /Proposed after reading external content\. Check the details carefully\./,
      ),
    ).toBeInTheDocument();
    expect(screen.getByText('To')).toBeInTheDocument();
    expect(screen.getByText('friend@example.test')).toBeInTheDocument();
    expect(screen.getByText('Cc')).toBeInTheDocument();
    expect(screen.getByText('cc@example.test')).toBeInTheDocument();
    expect(screen.getByText('Subject')).toBeInTheDocument();
    expect(screen.getByText('Synthetic report')).toBeInTheDocument();
    expect(
      screen.getByText('Full body text with a secret marker.'),
    ).toBeInTheDocument();
    expect(screen.queryByText('Exact arguments')).not.toBeInTheDocument();
  });

  it('renders calendar fields with the configured timezone and no taint warning', () => {
    render(<ApprovalCards approvals={[calendarCreate]} />);

    expect(
      screen.queryByText(/Proposed after reading external content/),
    ).not.toBeInTheDocument();
    expect(screen.getByText('Title')).toBeInTheDocument();
    expect(screen.getByText('Synthetic exam')).toBeInTheDocument();
    expect(screen.getByText('Start')).toBeInTheDocument();
    expect(screen.getByText('2026-12-23T09:00:00+05:30')).toBeInTheDocument();
    expect(screen.getByText('End')).toBeInTheDocument();
    expect(screen.getByText('Timezone')).toBeInTheDocument();
    expect(screen.getByText('Asia/Karachi')).toBeInTheDocument();
    expect(screen.getByText('Attendees')).toBeInTheDocument();
    expect(screen.getByText('student@example.test')).toBeInTheDocument();
    expect(screen.getByText('Location')).toBeInTheDocument();
    expect(screen.getByText('Room 12')).toBeInTheDocument();
  });

  it('shows a loading note for a redacted approval detail event', () => {
    render(<ApprovalCards approvals={[redactedDraft]} />);

    expect(screen.getByText('Loading full details…')).toBeInTheDocument();
    expect(screen.getByText('friend@example.test')).toBeInTheDocument();
    expect(screen.getByText('Synthetic draft')).toBeInTheDocument();
    expect(screen.getAllByText('(none)').length).toBeGreaterThan(0);
  });
});

describe('ApprovalCards lifecycle states', () => {
  it('explains rejected, executed and destructive states with plain guidance', () => {
    render(
      <ApprovalCards
        onApprove={() => {}}
        approvals={[
          { ...gmailSend, id: 'rej', status: 'rejected', decided_at: NOW_ISO },
          {
            ...calendarCreate,
            id: 'done',
            status: 'executed',
            executed_at: NOW_ISO,
          },
          {
            id: 'delete',
            tool_name: 'google_drive_delete_file',
            tier: 'approval',
            arguments: { file_id: 'file-1' },
            summary: 'Delete a Drive file.',
            status: 'pending',
            created_at: NOW_ISO,
          },
        ]}
      />,
    );
    expect(screen.getByText('Rejected. This action will not run.')).toBeInTheDocument();
    expect(screen.getByText('Completed. No further action is needed.')).toBeInTheDocument();
    expect(
      screen.getByText('Create calendar event'),
    ).toBeInTheDocument();
    expect(
      screen.getByText('This action is destructive and cannot be undone automatically.'),
    ).toBeInTheDocument();
    expect(screen.getByText('Delete Drive file permanently')).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: 'Approve' })).toHaveLength(1);
  });

  it('offers execute and reject for approved actions and explains expiry', () => {
    render(
      <ApprovalCards
        approvals={[
          approvedGmail,
          { ...gmailSend, id: 'expired', status: 'expired' },
        ]}
        onExecute={() => {}}
        onReject={() => {}}
      />,
    );
    expect(screen.getByRole('button', { name: 'Execute approved action' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Reject' })).toBeInTheDocument();
    expect(screen.getByText('Approved — run it when you are ready.')).toBeInTheDocument();
    expect(
      screen.getByText('Expired before a decision was made. Ask ATHENA to propose it again.'),
    ).toBeInTheDocument();
    expect(screen.getAllByText('Send Gmail message')).toHaveLength(2);
  });
});
