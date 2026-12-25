import { useMemo, useState } from 'react';
import type { DashboardMode, IntelligenceResponse, ToolApproval } from '../api/types';
import type { ChatErrorState } from '../hooks/useAthenaApp';
import { ApprovalCards } from './ApprovalCards';
import { ChatErrorBanner } from './Feedback';
import {
  AlertIcon,
  CalendarIcon,
  ConversationIcon,
  ShieldIcon,
  SparkIcon,
} from './Icons';
import { Composer } from './Composer';
import type { PendingImageAttachment } from '../lib/imageAttach';
import { LANDING_COPY } from '../lib/copy';
import type { MentionDocument, SmartInputTarget } from '../lib/smartInput';
import {
  VoiceMicButton,
  VoiceStatus,
  type VoiceControlsProps,
} from './VoiceControls';

interface ChatRouting {
  intelligence: IntelligenceResponse | null;
  selectedModelKey: string | null;
  onSelectModel: (modelKey: string | null) => void;
  isBusy: boolean;
  isUpdatingModel?: boolean;
  overrideError?: string | null;
}

const STARTERS = [
  {
    label: 'Untangle a decision',
    prompt: 'Help me untangle a decision I am weighing.',
    icon: SparkIcon,
  },
  {
    label: 'Shape a weekly plan',
    prompt: 'Help me shape a clear plan for the week ahead.',
    icon: CalendarIcon,
  },
  {
    label: 'Explain a concept',
    prompt: 'Explain a concept to me in simple terms.',
    icon: ConversationIcon,
  },
];

interface ChatLandingProps {
  mode: DashboardMode;
  canChat: boolean;
  unavailableReason: string | null;
  isStreaming: boolean;
  isStarting: boolean;
  chatError: ChatErrorState | null;
  routing: ChatRouting;
  voice: VoiceControlsProps;
  toolsEnabled: boolean;
  onToggleTools: () => void;
  toolApprovals: ToolApproval[];
  approvalBusyId: string | null;
  approvalActionError: string | null;
  onApproveApproval: (approvalId: string) => void;
  onRejectApproval: (approvalId: string) => void;
  onExecuteApproval: (approvalId: string) => void;
  onExpireApproval: (approvalId: string) => void;
  focusSignal: number;
  draft: string;
  onDraftChange: (value: string) => void;
  onSend: (content: string) => void;
  onStop: () => void;
  onRetryChat: () => void;
  onReloadChat: () => void;
  onDismissChatError: () => void;
  onNavigate?: (target: SmartInputTarget) => void;
  pendingImages?: PendingImageAttachment[];
  onAddImages?: (files: File[]) => void;
  onRemoveImage?: (id: string) => void;
  imageError?: string | null;
  imageHint?: string | null;
  imageBusy?: boolean;
  documentMentions?: MentionDocument[];
  onUploadDocument?: (file: File) => void | Promise<unknown>;
  uploadBusy?: boolean;
  uploadError?: string | null;
}

export function ChatLanding({
  mode,
  canChat,
  unavailableReason,
  isStreaming,
  isStarting,
  chatError,
  routing,
  voice,
  toolsEnabled,
  onToggleTools,
  toolApprovals,
  approvalBusyId,
  approvalActionError,
  onApproveApproval,
  onRejectApproval,
  onExecuteApproval,
  onExpireApproval,
  focusSignal,
  draft,
  onDraftChange,
  onSend,
  onStop,
  onRetryChat,
  onReloadChat,
  onDismissChatError,
  onNavigate,
  pendingImages,
  onAddImages,
  onRemoveImage,
  imageError,
  imageHint,
  imageBusy,
  documentMentions,
  onUploadDocument,
  uploadBusy,
  uploadError,
}: ChatLandingProps) {
  const [starterFocus, setStarterFocus] = useState(0);
  const voiceActive = voice.state !== 'idle' && voice.state !== 'error';
  const providerLabels = useMemo(
    () =>
      Object.fromEntries(
        (routing.intelligence?.registry.providers ?? []).map((provider) => [
          provider.id,
          provider.label,
        ]),
      ),
    [routing.intelligence],
  );

  const handleSend = (content: string) => {
    onDraftChange('');
    onSend(content);
  };

  const chooseStarter = (prompt: string) => {
    onDraftChange(prompt);
    setStarterFocus((nonce) => nonce + 1);
  };

  const heading = LANDING_COPY.heading;
  const headingLead = heading.replace(/\s*\S+\.$/, '');
  const headingAccent = heading.slice(headingLead.length).trim();

  return (
    <section className="landing" aria-labelledby="landing-title">
      <div className="landing-aura" aria-hidden="true">
        <span className="landing-aura-orb landing-aura-orb--a" />
        <span className="landing-aura-orb landing-aura-orb--b" />
        <span className="landing-aura-orb landing-aura-orb--c" />
        <span className="landing-aura-grid" />
      </div>
      <div className="landing-inner">
        <div className="landing-hero">
          <p className="eyebrow">
            {mode === 'demo' ? LANDING_COPY.demoEyebrow : LANDING_COPY.liveEyebrow}
          </p>
          <h1 id="landing-title">
            {headingLead} <em>{headingAccent}</em>
          </h1>
          <p className="landing-lede">
            {mode === 'demo' ? LANDING_COPY.demoLede : LANDING_COPY.liveLede}
          </p>
        </div>

        <div className="landing-composer">
          {routing.overrideError && (
            <div className="chat-error" role="alert">
              <AlertIcon size={18} />
              <div className="chat-error-copy">
                <strong>Could not update conversation model</strong>
                <p>{routing.overrideError}</p>
              </div>
            </div>
          )}
          {chatError && (
            <ChatErrorBanner
              error={chatError}
              onRetrySend={onRetryChat}
              onReload={onReloadChat}
              onDismiss={onDismissChatError}
            />
          )}
          <VoiceStatus {...voice} />
          <ApprovalCards
            approvals={toolApprovals}
            busyId={approvalBusyId}
            actionError={approvalActionError}
            onApprove={onApproveApproval}
            onReject={onRejectApproval}
            onExecute={onExecuteApproval}
            onExpire={onExpireApproval}
          />
          <Composer
            variant="hero"
            value={draft}
            onChange={onDraftChange}
            onSubmit={handleSend}
            onStop={onStop}
            isStreaming={isStreaming}
            isStarting={isStarting}
            disabled={!canChat}
            unavailableReason={unavailableReason}
            autoFocus
            focusSignal={focusSignal + starterFocus}
            voiceSlot={<VoiceMicButton {...voice} />}
            voiceActive={voiceActive}
            toolsEnabled={toolsEnabled}
            onToggleTools={onToggleTools}
            models={routing.intelligence?.registry.models ?? []}
            providerLabels={providerLabels}
            selectedModelKey={routing.selectedModelKey}
            onSelectModel={routing.onSelectModel}
            modelDisabled={
              !canChat ||
              !routing.intelligence ||
              routing.isBusy ||
              routing.isUpdatingModel === true
            }
            onNavigate={onNavigate}
            pendingImages={pendingImages}
            onAddImages={onAddImages}
            onRemoveImage={onRemoveImage}
            imageError={imageError}
            imageHint={imageHint}
            imageBusy={imageBusy}
            documentMentions={documentMentions}
            onUploadDocument={onUploadDocument}
            uploadBusy={uploadBusy}
            uploadError={uploadError}
          />
        </div>

        <div className="starter-section">
          <span className="starter-label">Or try a starting point</span>
          <div className="starter-grid">
            {STARTERS.map((starter) => (
              <button
                key={starter.label}
                type="button"
                className="starter-chip"
                onClick={() => chooseStarter(starter.prompt)}
                disabled={!canChat || voiceActive}
              >
                <span className="starter-chip-icon" aria-hidden="true">
                  <starter.icon size={15} />
                </span>
                <span className="starter-chip-label">{starter.label}</span>
              </button>
            ))}
          </div>
        </div>

        <p className="landing-footnote">
          {mode === 'demo' ? (
            <>
              <SparkIcon size={14} />
              Synthetic demo data lives in memory and resets when you reload.
            </>
          ) : (
            <>
              <ShieldIcon size={14} />
              Local-only interface. Conversations persist in your backend database.
            </>
          )}
        </p>
      </div>
    </section>
  );
}
