import { useEffect, useId, useRef } from 'react';
import type { FormEvent, KeyboardEvent, ReactNode } from 'react';
import { SendIcon, StopIcon } from './Icons';

interface ComposerProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: (content: string) => void;
  onStop: () => void;
  isStreaming: boolean;
  isStarting: boolean;
  disabled: boolean;
  unavailableReason: string | null;
  variant: 'hero' | 'thread';
  autoFocus?: boolean;
  focusSignal?: number;
  maxLength?: number;
  /** Rendered inside the composer action row (for example the voice button). */
  voiceSlot?: ReactNode;
  /** Disable text entry while a voice turn is capturing or playing. */
  voiceActive?: boolean;
  /** Whether model tool calling is enabled for the next message. */
  toolsEnabled?: boolean;
  /** Toggle tool calling for this session (component state, not persisted). */
  onToggleTools?: () => void;
}

export function Composer({
  value,
  onChange,
  onSubmit,
  onStop,
  isStreaming,
  isStarting,
  disabled,
  unavailableReason,
  variant,
  autoFocus = false,
  focusSignal,
  maxLength = 8000,
  voiceSlot,
  voiceActive = false,
  toolsEnabled = true,
  onToggleTools,
}: ComposerProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const inputId = useId();
  const hintId = useId();
  const toolsId = useId();

  useEffect(() => {
    const textarea = textareaRef.current;
    if (!textarea) {
      return;
    }
    textarea.style.height = 'auto';
    const nextHeight = Math.min(textarea.scrollHeight, 220);
    textarea.style.height = `${Math.max(nextHeight, 24)}px`;
  }, [value]);

  const inputDisabled = disabled || voiceActive;

  useEffect(() => {
    if (autoFocus && !inputDisabled) {
      textareaRef.current?.focus();
    }
  }, [autoFocus, inputDisabled]);

  useEffect(() => {
    if (focusSignal !== undefined && !inputDisabled) {
      textareaRef.current?.focus();
    }
  }, [focusSignal, inputDisabled]);

  const trimmed = value.trim();
  const submitDisabled =
    inputDisabled || isStarting || isStreaming || trimmed.length === 0;

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (submitDisabled) {
      return;
    }
    onSubmit(trimmed);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      if (!submitDisabled) {
        event.currentTarget.form?.requestSubmit();
      }
    }
  };

  const showCount = value.length > maxLength * 0.8;
  const hintText = voiceActive
    ? 'Voice interaction in progress — text input is paused until it finishes.'
    : disabled && unavailableReason
      ? unavailableReason
      : isStreaming
        ? 'ATHENA is replying — press Stop to cancel.'
        : 'Enter to send · Shift + Enter for a new line';

  return (
    <form className={`composer composer--${variant}`} onSubmit={handleSubmit}>
      <div
        className={`composer-box ${inputDisabled ? 'is-disabled' : ''} ${
          voiceActive ? 'is-voice-active' : ''
        }`}
      >
        <label htmlFor={inputId} className="sr-only">
          Message ATHENA
        </label>
        <textarea
          id={inputId}
          ref={textareaRef}
          className="composer-input"
          rows={1}
          value={value}
          maxLength={maxLength}
          placeholder={
            voiceActive
              ? 'Voice interaction in progress…'
              : disabled
                ? 'Chat is unavailable'
                : 'Write a message to ATHENA…'
          }
          disabled={inputDisabled}
          aria-describedby={hintId}
          onChange={(event) => onChange(event.target.value)}
          onKeyDown={handleKeyDown}
        />
        <div className="composer-controls">
          {voiceSlot}
          {isStreaming ? (
            <button type="button" className="stop-button" onClick={onStop}>
              <StopIcon size={13} />
              <span>Stop</span>
            </button>
          ) : (
            <button
              type="submit"
              className="send-button"
              disabled={submitDisabled}
              aria-label={isStarting ? 'Starting conversation' : 'Send message'}
            >
              {isStarting ? (
                <span className="spinner spinner--small" aria-hidden="true" />
              ) : (
                <SendIcon size={16} />
              )}
              <span>{isStarting ? 'Starting' : 'Send'}</span>
            </button>
          )}
        </div>
      </div>
      <div className="composer-meta" id={hintId}>
        <span
          className={`composer-hint ${
            disabled && unavailableReason ? 'is-warning' : ''
          }`}
        >
          {hintText}
        </span>
        {showCount && (
          <span className="composer-count">
            {value.length} / {maxLength}
          </span>
        )}
        {onToggleTools && (
          <label className="tools-toggle" htmlFor={toolsId}>
            <input
              id={toolsId}
              type="checkbox"
              checked={toolsEnabled}
              onChange={onToggleTools}
              disabled={inputDisabled || isStreaming}
            />
            <span>Tools</span>
          </label>
        )}
      </div>
    </form>
  );
}
