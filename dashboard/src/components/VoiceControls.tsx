import type { CSSProperties } from 'react';
import type { VoiceState, VoiceTimings } from '../api/types';
import { CloseIcon, MicIcon, StopIcon } from './Icons';
import { OrbIndicator, type OrbActivity } from './OrbIndicator';

export interface VoiceControlsProps {
  state: VoiceState;
  level: number;
  transcript: string | null;
  notice: string | null;
  error: string | null;
  ttsMode: 'browser' | 'server' | null;
  timings: VoiceTimings | null;
  canUseVoice: boolean;
  unavailableReason: string | null;
  onPress: () => void;
  onCancel: () => void;
  onDismissError: () => void;
}

function isVoiceActiveState(state: VoiceState): boolean {
  return state !== 'idle' && state !== 'error';
}

function voiceOrbActivity(state: VoiceState): OrbActivity {
  switch (state) {
    case 'permission_request':
      return 'waiting';
    case 'transcribing':
      return 'transcribing';
    case 'speaking':
      return 'generating';
    default:
      return 'thinking';
  }
}

function micLabel(state: VoiceState, canUseVoice: boolean): string {
  switch (state) {
    case 'permission_request':
      return 'Cancel microphone request';
    case 'listening':
      return 'Send voice recording';
    case 'transcribing':
    case 'thinking':
    case 'speaking':
      return 'Interrupt and speak again';
    default:
      return canUseVoice ? 'Start voice input' : 'Voice input unavailable';
  }
}

function statusText(props: VoiceControlsProps): string {
  switch (props.state) {
    case 'idle':
      return props.canUseVoice
        ? 'Voice ready'
        : (props.unavailableReason ?? 'Voice input is unavailable.');
    case 'permission_request':
      return 'Waiting for microphone permission…';
    case 'listening':
      return 'Listening… press the microphone again to send';
    case 'transcribing':
      return 'Transcribing…';
    case 'thinking':
      return 'Thinking…';
    case 'speaking':
      return 'Speaking… press the microphone to interrupt';
    case 'interrupted':
      return 'Interrupted';
    case 'error':
      return props.error ?? 'Voice input failed.';
  }
}

function formatMs(value: number | null): string {
  if (value === null) {
    return '—';
  }
  return `${Math.round(value)} ms`;
}

function timingsText(timings: VoiceTimings): string {
  return [
    `STT ${formatMs(timings.stt_ms)}`,
    `LLM ${formatMs(timings.llm_ms)}`,
    `first speech ${formatMs(timings.tts_first_chunk_ms)}`,
    `total ${formatMs(timings.total_ms)}`,
  ].join(' · ');
}

export function VoiceMicButton(props: VoiceControlsProps) {
  const { state, canUseVoice, unavailableReason, onPress } = props;
  const active = isVoiceActiveState(state);
  const idleLike = !active;
  const disabled = idleLike && !canUseVoice;
  const label = micLabel(state, canUseVoice);
  const busy =
    state === 'permission_request' ||
    state === 'transcribing' ||
    state === 'thinking';
  const showStop = state === 'listening';

  return (
    <button
      type="button"
      className={`voice-mic-button voice-mic-button--${state} ${
        state === 'listening' ? 'is-listening' : ''
      }`}
      aria-label={label}
      title={
        disabled
          ? (unavailableReason ?? 'Voice input is unavailable.')
          : label
      }
      disabled={disabled}
      onClick={onPress}
    >
      {busy ? (
        <span className="spinner spinner--small" aria-hidden="true" />
      ) : showStop ? (
        <StopIcon size={13} />
      ) : (
        <MicIcon size={17} />
      )}
      <span>{showStop ? 'Send voice' : active ? 'Interrupt' : 'Voice'}</span>
    </button>
  );
}

export function VoiceStatus(props: VoiceControlsProps) {
  const {
    state,
    level,
    transcript,
    notice,
    timings,
    onCancel,
    onDismissError,
  } = props;
  const active = isVoiceActiveState(state);
  const isError = state === 'error';
  const text = statusText(props);
  const showTimings = state === 'idle' && timings !== null;
  const safeLevel = Math.max(0, Math.min(1, Number.isFinite(level) ? level : 0));

  return (
    <div
      className={`voice-status voice-status--${state} ${
        isError ? 'voice-status--error' : ''
      }`}
      role={isError ? 'alert' : 'status'}
      aria-live={isError ? 'assertive' : 'polite'}
    >
      {active && (
        <div
          className={`voice-orb voice-orb--${state}`}
          aria-hidden="true"
          data-voice-state={state}
          style={{ '--voice-level': safeLevel } as CSSProperties}
        >
          <span className="voice-orb-halo" />
          <span className="voice-orb-ring" />
          <span className="voice-orb-core">
            {state === 'listening' ? (
              <MicIcon size={16} />
            ) : state === 'speaking' ? (
              <span className="voice-orb-bars">
                <span />
                <span />
                <span />
              </span>
            ) : (
              <span className="voice-orb-dots">
                <OrbIndicator activity={voiceOrbActivity(state)} size={18} />
              </span>
            )}
          </span>
        </div>
      )}
      <div className="voice-status-main">
        <div className="voice-status-row">
          {state === 'listening' ? (
            <span
              className="voice-level"
              role="meter"
              aria-label="Microphone input level"
              aria-valuemin={0}
              aria-valuemax={1}
              aria-valuenow={safeLevel}
            >
              <span
                className="voice-level-fill"
                style={{ transform: `scaleX(${safeLevel})` }}
              />
            </span>
          ) : state === 'speaking' ? (
            <span className="voice-speaking-bars" aria-hidden="true">
              <span />
              <span />
              <span />
            </span>
          ) : null}
          <span className="voice-status-text">{text}</span>
          {active && (
            <button
              type="button"
              className="voice-cancel-button"
              onClick={onCancel}
            >
              <CloseIcon size={14} />
              <span>Cancel voice</span>
            </button>
          )}
          {isError && (
            <button
              type="button"
              className="voice-cancel-button"
              onClick={onDismissError}
            >
              <CloseIcon size={14} />
              <span>Dismiss</span>
            </button>
          )}
        </div>
        {notice && state !== 'error' && (
          <p className="voice-status-notice">{notice}</p>
        )}
        {transcript && (
          <p className="voice-transcript">
            <span className="voice-transcript-label">Heard</span>
            <span>{transcript}</span>
          </p>
        )}
        {showTimings && timings && (
          <p className="voice-timings">{timingsText(timings)}</p>
        )}
      </div>
    </div>
  );
}
