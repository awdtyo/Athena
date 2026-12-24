import { ActivityChipList } from './ActivityChip';
import { ApprovalCards } from './ApprovalCards';
import { CitationPill, CitationText } from './CitationPill';
import { CloseIcon, SearchIcon } from './Icons';
import { Markdown } from './Markdown';
import { SourceList } from './SourceList';
import type { ChatToolCall, ToolApproval } from '../api/types';
const NOW_ISO = '2026-12-24T09:00:00.000Z';

const SWATCHES = [
  { name: 'Background', token: '--color-bg' },
  { name: 'Deep', token: '--color-bg-deep' },
  { name: 'Surface', token: '--color-surface' },
  { name: 'Raised', token: '--color-surface-raised' },
  { name: 'Muted', token: '--color-surface-muted' },
  { name: 'Accent', token: '--color-accent' },
  { name: 'Accent ink', token: '--color-accent-ink' },
  { name: 'Success', token: '--color-success' },
  { name: 'Warning', token: '--color-warning' },
  { name: 'Danger', token: '--color-danger' },
  { name: 'Demo', token: '--color-demo' },
  { name: 'Border', token: '--color-border-strong' },
];

const SAMPLE_CITATIONS = [
  { marker: 'S1', url: 'https://example.org/spaced-repetition', title: 'Spaced repetition overview', domain: 'example.org' },
  { marker: 'S2', url: 'https://notes.example.com/time-blocking', title: 'Time blocking field notes', domain: 'notes.example.com' },
];

function sampleToolCall(status: string, id: string, label: string): ChatToolCall {
  return {
    id,
    conversation_id: 'styleguide',
    user_message_id: 'user-1',
    assistant_message_id: 'assistant-1',
    tool_call_id: id,
    round_index: 0,
    tool_name: 'google_gmail_search',
    tier: 'free',
    label,
    arguments: {},
    status,
    summary: status === 'completed' ? 'Found 3 messages' : null,
    created_at: NOW_ISO,
    updated_at: NOW_ISO,
  };
}

const SAMPLE_APPROVALS: ToolApproval[] = [
  {
    id: 'sg-approved',
    tool_name: 'google_gmail_create_draft',
    tier: 'approval',
    arguments: {
      to: 'friend@example.test',
      subject: 'Weekly plan',
      body: 'A short synthetic draft for the styleguide.',
    },
    summary: 'Draft an email to friend@example.test.',
    status: 'approved',
    created_at: NOW_ISO,
    tainted: true,
  },
  {
    id: 'sg-executed',
    tool_name: 'google_calendar_create_event',
    tier: 'approval',
    arguments: {
      summary: 'Focused study session',
      start: '2026-12-24T09:00:00+05:30',
      end: '2026-12-24T10:00:00+05:30',
      timezone: 'Asia/Karachi',
    },
    summary: 'Create a calendar event.',
    status: 'executed',
    created_at: NOW_ISO,
    executed_at: NOW_ISO,
  },
  {
    id: 'sg-rejected',
    tool_name: 'google_drive_delete_file',
    tier: 'approval',
    arguments: { file_id: 'file-123' },
    summary: 'Delete a Drive file.',
    status: 'rejected',
    created_at: NOW_ISO,
    decided_at: NOW_ISO,
  },
];

const MARKDOWN_SAMPLE = [
  '### A calm reply',
  '',
  'ATHENA writes short, source-linked answers with **clear emphasis** and `inline code`.',
  '',
  '> Keep the signal, drop the noise.',
  '',
  '```ts',
  'const plan = ["review", "practice", "rest"];',
  'export const next = (i: number) => plan[i % plan.length];',
  '```',
  '',
  '| Mode | When |',
  '| --- | --- |',
  '| Focus | Deep work |',
  '| Quiet | Recovery |',
  '',
  'Read the [public notes](https://example.org/notes) or write to [the team](mailto:hello@example.org).',
].join('\n');

export function StyleguidePage({ onClose }: { onClose?: () => void }) {
  return (
    <div className="styleguide">
      <header className="styleguide-head">
        <div>
          <p className="eyebrow">Design system · dev and demo only</p>
          <h1 className="styleguide-title">Styleguide</h1>
          <p className="styleguide-lede">
            Tokens, type and interface pieces in the current theme. Switch dark, light and auto
            from the topbar or command palette to check both palettes.
          </p>
        </div>
        {onClose && (
          <button type="button" className="button button--small" onClick={onClose}>
            <CloseIcon size={14} />
            <span>Back to app</span>
          </button>
        )}
      </header>

      <section className="styleguide-section" aria-labelledby="sg-colors">
        <h2 id="sg-colors">Colour tokens</h2>
        <div className="styleguide-swatches">
          {SWATCHES.map((swatch) => (
            <div className="styleguide-swatch" key={swatch.token}>
              <span
                className="styleguide-swatch-chip"
                style={{ background: `var(${swatch.token})` }}
                aria-hidden="true"
              />
              <span className="styleguide-swatch-name">{swatch.name}</span>
              <code>{swatch.token}</code>
            </div>
          ))}
        </div>
      </section>

      <section className="styleguide-section" aria-labelledby="sg-type">
        <h2 id="sg-type">Typography</h2>
        <div className="styleguide-type">
          <p className="styleguide-display">Good evening, sir.</p>
          <h3>Serif display heading</h3>
          <p>
            Body copy uses Inter at a comfortable line height for reading long answers without
            strain.
          </p>
          <p className="styleguide-small">Secondary text and meta use the smaller scale.</p>
          <code className="styleguide-mono">const mono = &quot;JetBrains Mono&quot;;</code>
        </div>
      </section>

      <section className="styleguide-section" aria-labelledby="sg-buttons">
        <h2 id="sg-buttons">Buttons and inputs</h2>
        <div className="styleguide-row">
          <button type="button" className="button button--primary">
            Primary action
          </button>
          <button type="button" className="button">
            Secondary
          </button>
          <button type="button" className="button button--small">
            Small
          </button>
          <button type="button" className="button button--primary" disabled>
            Disabled
          </button>
          <button type="button" className="icon-button" aria-label="Search sample">
            <SearchIcon size={17} />
          </button>
        </div>
        <div className="styleguide-row styleguide-row--field">
          <label className="styleguide-field">
            <span>Search</span>
            <input type="text" placeholder="Search notes…" defaultValue="" />
          </label>
          <span className="badge">Neutral badge</span>
          <span className="badge badge--ok">Ready</span>
          <span className="status-pill status-pill--demo">Demo</span>
        </div>
        <div className="styleguide-skeleton" aria-hidden="true">
          <span className="skeleton skeleton-line skeleton-line--wide" />
          <span className="skeleton skeleton-line skeleton-line--medium" />
          <span className="skeleton skeleton-line skeleton-line--short" />
        </div>
      </section>

      <section className="styleguide-section" aria-labelledby="sg-citations">
        <h2 id="sg-citations">Citations and sources</h2>
        <p className="p6-answer">
          <CitationText
            text="Focused study sessions work best when they are short and spaced [S1], and time blocking makes the plan concrete [S2]."
            citations={SAMPLE_CITATIONS}
          />
        </p>
        <div className="styleguide-row">
          {SAMPLE_CITATIONS.map((citation) => (
            <CitationPill key={citation.marker} {...citation} />
          ))}
        </div>
        <SourceList
          sources={SAMPLE_CITATIONS.map((c) => ({
            id: c.marker,
            url: c.url,
            title: c.title,
            domain: c.domain,
          }))}
        />
      </section>

      <section className="styleguide-section" aria-labelledby="sg-activity">
        <h2 id="sg-activity">Activity chips</h2>
        <ActivityChipList
          calls={[
            sampleToolCall('running', 'sg-1', 'Searching Gmail'),
            sampleToolCall('completed', 'sg-2', 'Reading Gmail'),
            sampleToolCall('pending_approval', 'sg-3', 'Sending Gmail'),
            sampleToolCall('failed', 'sg-4', 'Checking Calendar'),
          ]}
        />
      </section>

      <section className="styleguide-section" aria-labelledby="sg-approvals">
        <h2 id="sg-approvals">Approval cards</h2>
        <ApprovalCards approvals={SAMPLE_APPROVALS} onExecute={() => {}} onReject={() => {}} onExpire={() => {}} />
      </section>

      <section className="styleguide-section" aria-labelledby="sg-markdown">
        <h2 id="sg-markdown">Markdown and code</h2>
        <div className="styleguide-markdown">
          <Markdown content={MARKDOWN_SAMPLE} />
        </div>
      </section>
    </div>
  );
}
