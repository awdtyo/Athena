import { useEffect, useId, useMemo, useRef, useState } from 'react';
import type { FormEvent, KeyboardEvent, ReactNode } from 'react';
import type { ModelInfo } from '../api/types';
import {
  applySmartInput,
  findSmartInputTrigger,
  type SmartInputSuggestion,
  type SmartInputTarget,
} from '../lib/smartInput';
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
  /** Models available for the next message. */
  models: ModelInfo[];
  selectedModelKey: string | null;
  onSelectModel: (modelKey: string | null) => void;
  modelDisabled?: boolean;
  /** Navigate to an existing service for slash commands (memory/files/Google). */
  onNavigate?: (target: SmartInputTarget) => void;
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
  models,
  selectedModelKey,
  onSelectModel,
  modelDisabled = false,
  onNavigate,
}: ComposerProps) {
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const inputId = useId();
  const hintId = useId();
  const toolsId = useId();
  const modelId = useId();
  const smartListId = useId();
  const [caret, setCaret] = useState(0);
  const [activeChoice, setActiveChoice] = useState<{
    key: string | null;
    index: number;
  }>({ key: null, index: 0 });
  const [dismissedKey, setDismissedKey] = useState<string | null>(null);

  const inputDisabled = disabled || voiceActive;

  const smart = useMemo(() => {
    if (inputDisabled || isStarting || isStreaming) {
      return null;
    }
    const trigger = findSmartInputTrigger(value, caret);
    if (!trigger || trigger.key === dismissedKey) {
      return null;
    }
    return trigger;
  }, [value, caret, dismissedKey, inputDisabled, isStarting, isStreaming]);

  const smartKey = smart?.key ?? null;
  const activeIndex =
    activeChoice.key === smartKey ? activeChoice.index : 0;
  const resolvedIndex = smart ? Math.min(activeIndex, smart.items.length - 1) : 0;
  const setActiveIndex = (value: number | ((index: number) => number)) => {
    setActiveChoice((current) => {
      const base = current.key === smartKey ? current.index : 0;
      const next = typeof value === 'function' ? value(base) : value;
      return { key: smartKey, index: next };
    });
  };

  useEffect(() => {
    const textarea = textareaRef.current;
    if (!textarea) {
      return;
    }
    textarea.style.height = 'auto';
    const nextHeight = Math.min(textarea.scrollHeight, 220);
    textarea.style.height = `${Math.max(nextHeight, 24)}px`;
  }, [value]);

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

  const syncCaret = (element: HTMLTextAreaElement) => {
    setCaret(element.selectionStart ?? element.value.length);
  };

  const chooseSuggestion = (suggestion: SmartInputSuggestion) => {
    if (!smart) {
      return;
    }
    const result = applySmartInput(value, smart, suggestion);
    onChange(result.value);
    setCaret(result.caret);
    setDismissedKey(null);
    if (result.navigate) {
      onNavigate?.(result.navigate);
      return;
    }
    window.setTimeout(() => {
      const textarea = textareaRef.current;
      if (!textarea) {
        return;
      }
      textarea.focus();
      textarea.setSelectionRange(result.caret, result.caret);
    }, 0);
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    const composing = event.nativeEvent.isComposing;
    if (smart && !composing) {
      if (event.key === 'ArrowDown') {
        event.preventDefault();
        setActiveIndex((index) => (index + 1) % smart.items.length);
        return;
      }
      if (event.key === 'ArrowUp') {
        event.preventDefault();
        setActiveIndex((index) => (index - 1 + smart.items.length) % smart.items.length);
        return;
      }
      if ((event.key === 'Enter' && !event.shiftKey) || event.key === 'Tab') {
        event.preventDefault();
        const suggestion = smart.items[resolvedIndex];
        if (suggestion) {
          chooseSuggestion(suggestion);
        }
        return;
      }
      if (event.key === 'Escape') {
        event.preventDefault();
        setDismissedKey(smart.key);
        return;
      }
    }
    if (event.key === 'Enter' && !event.shiftKey && !composing) {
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
        : 'Enter to send · Shift + Enter for a new line · / for commands · @ to reference a service';

  return (
    <form className={`composer composer--${variant}`} onSubmit={handleSubmit}>
      {smart && (
        <div
          className="smart-input-popover"
          id={smartListId}
          role="listbox"
          aria-label={smart.mode === 'command' ? 'Slash commands' : 'Mentions'}
        >
          <p className="smart-input-heading">
            {smart.mode === 'command' ? 'Commands' : 'Reference a service'}
          </p>
          {smart.items.map((item, index) => (
            <button
              key={item.id}
              id={`${smartListId}-${item.id}`}
              type="button"
              role="option"
              aria-selected={index === resolvedIndex}
              className={`smart-input-option ${index === resolvedIndex ? 'is-active' : ''}`}
              onMouseDown={(event) => event.preventDefault()}
              onMouseEnter={() => setActiveIndex(index)}
              onClick={() => chooseSuggestion(item)}
            >
              <span className="smart-input-label">{item.label}</span>
              <span className="smart-input-hint">{item.hint}</span>
            </button>
          ))}
        </div>
      )}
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
          aria-autocomplete="list"
          aria-expanded={Boolean(smart)}
          aria-controls={smart ? smartListId : undefined}
          aria-activedescendant={
            smart ? `${smartListId}-${smart.items[resolvedIndex]?.id}` : undefined
          }
          onChange={(event) => {
            onChange(event.target.value);
            setCaret(event.target.selectionStart ?? event.target.value.length);
            setDismissedKey(null);
          }}
          onKeyDown={handleKeyDown}
          onKeyUp={(event) => syncCaret(event.currentTarget)}
          onClick={(event) => syncCaret(event.currentTarget)}
          onSelect={(event) => syncCaret(event.currentTarget)}
        />
        <div className="composer-controls">
          {voiceSlot}
          <div className="model-select">
            <label className="model-select-label" htmlFor={modelId}>
              Model
            </label>
            <select
              id={modelId}
              value={selectedModelKey ?? ''}
              onChange={(event) => onSelectModel(event.target.value || null)}
              disabled={modelDisabled}
              aria-label="Model for this message"
              title="Model for this message"
            >
              <option value="">Active route</option>
              {models.map((model) => (
                <option
                  key={model.key}
                  value={model.key}
                  disabled={!model.available && model.key !== selectedModelKey}
                >
                  {model.label} — {model.provider} / {model.model_id}
                </option>
              ))}
            </select>
          </div>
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
