import { useState } from 'react';
import type { DashboardMode, IntelligenceResponse, ToolApproval } from '../api/types';
import type { ChatErrorState } from '../hooks/useAthenaApp';
import { ApprovalCards } from './ApprovalCards';
import { ChatErrorBanner } from './Feedback';
import { ShieldIcon, SparkIcon } from './Icons';
import { Composer } from './Composer';
import {
  VoiceMicButton,
  VoiceStatus,
  type VoiceControlsProps,
} from './VoiceControls';

interface ChatRouting {
  intelligence: IntelligenceResponse | null;
  temporaryModelKey: string | null;
  onSelectTemporaryModel: (modelKey: string | null) => void;
  isBusy: boolean;
}

const STARTERS = [
  {
    label: 'Untangle a decision',
    prompt: 'Help me untangle a decision I am weighing.',
  },
  {
    label: 'Shape a weekly plan',
    prompt: 'Help me shape a clear plan for the week ahead.',
  },
  {
    label: 'Explain a concept',
    prompt: 'Explain a concept to me in simple terms.',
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
  onSend: (content: string) => void;
  onStop: () => void;
  onRetryChat: () => void;
  onReloadChat: () => void;
  onDismissChatError: () => void;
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
  onSend,
  onStop,
  onRetryChat,
  onReloadChat,
  onDismissChatError,
}: ChatLandingProps) {
  const [draft, setDraft] = useState('');
  const [starterFocus, setStarterFocus] = useState(0);
  const voiceActive = voice.state !== 'idle' && voice.state !== 'error';

  const handleSend = (content: string) => {
    setDraft('');
    onSend(content);
  };

  const chooseStarter = (prompt: string) => {
    setDraft(prompt);
    setStarterFocus((nonce) => nonce + 1);
  };

  return (
    <section className="landing" aria-labelledby="landing-title">
      <div className="landing-inner">
        <div className="landing-hero">
          <p className="eyebrow">{mode === 'demo' ? 'Demo workspace' : 'Private workspace'}</p>
          <h1 id="landing-title">A quiet space to think.</h1>
          <p className="landing-lede">
            {mode === 'demo'
              ? 'Preview ATHENA with synthetic conversations. Nothing here connects to the backend or a model provider.'
              : 'Start a conversation with ATHENA. Messages are saved by your local backend and sent only to the provider it is configured to use.'}
          </p>
        </div>

        <div className="landing-composer">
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
            onChange={setDraft}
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
            selectedModelKey={routing.temporaryModelKey}
            onSelectModel={routing.onSelectTemporaryModel}
            modelDisabled={!canChat || !routing.intelligence || routing.isBusy}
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
                <SparkIcon size={15} />
                <span>{starter.label}</span>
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
