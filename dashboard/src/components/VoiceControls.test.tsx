import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { VoiceState } from '../api/types';
import {
  VoiceMicButton,
  VoiceStatus,
  type VoiceControlsProps,
} from './VoiceControls';

function voiceProps(overrides: Partial<VoiceControlsProps> = {}): VoiceControlsProps {
  return {
    state: 'idle',
    level: 0,
    transcript: null,
    notice: null,
    error: null,
    ttsMode: null,
    timings: null,
    canUseVoice: true,
    unavailableReason: null,
    onPress: () => {},
    onCancel: () => {},
    onDismissError: () => {},
    ...overrides,
  };
}

describe('VoiceStatus', () => {
  it('shows the quiet idle label, timings and no orb', () => {
    const { container } = render(
      <VoiceStatus
        {...voiceProps({
          timings: { stt_ms: 120, llm_ms: 340, tts_first_chunk_ms: 80, total_ms: 900 },
        })}
      />,
    );
    expect(screen.getByRole('status')).toHaveTextContent('Voice ready');
    expect(screen.getByText(/STT 120 ms/)).toBeInTheDocument();
    expect(container.querySelector('.voice-orb')).toBeNull();
    expect(screen.queryByRole('meter')).toBeNull();
  });

  it('shows an orb and clamped level meter while listening', () => {
    const onCancel = vi.fn();
    const { container } = render(
      <VoiceStatus
        {...voiceProps({ state: 'listening', level: 1.8, onCancel })}
      />,
    );
    expect(
      screen.getByText('Listening… press the microphone again to send'),
    ).toBeInTheDocument();
    const meter = screen.getByRole('meter', { name: 'Microphone input level' });
    expect(meter).toHaveAttribute('aria-valuenow', '1');
    const orb = container.querySelector('.voice-orb--listening') as HTMLElement;
    expect(orb).not.toBeNull();
    expect(orb).toHaveAttribute('aria-hidden', 'true');
    expect(orb.style.getPropertyValue('--voice-level')).toBe('1');
    fireEvent.click(screen.getByRole('button', { name: 'Cancel voice' }));
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it('shows a speaking orb with bars and a caption-style transcript', () => {
    const { container } = render(
      <VoiceStatus
        {...voiceProps({
          state: 'speaking',
          transcript: 'Turn the lights down.',
        })}
      />,
    );
    expect(
      screen.getByText('Speaking… press the microphone to interrupt'),
    ).toBeInTheDocument();
    expect(container.querySelector('.voice-orb--speaking .voice-orb-bars')).not.toBeNull();
    const caption = container.querySelector('.voice-transcript') as HTMLElement;
    expect(caption).toHaveTextContent('Heard');
    expect(caption).toHaveTextContent('Turn the lights down.');
  });

  it.each<VoiceState>(['transcribing', 'thinking', 'permission_request'])(
    'shows a thinking-style orb for %s',
    (state) => {
      const { container } = render(<VoiceStatus {...voiceProps({ state })} />);
      const orb = container.querySelector(`.voice-orb--${state}`);
      expect(orb).not.toBeNull();
      expect(orb?.querySelector('.voice-orb-dots')).not.toBeNull();
      expect(container.querySelector('.voice-status-main')).not.toBeNull();
    },
  );

  it('uses an alert with a dismiss action for errors', () => {
    const onDismissError = vi.fn();
    const { container } = render(
      <VoiceStatus
        {...voiceProps({
          state: 'error',
          error: 'Microphone permission was denied.',
          onDismissError,
        })}
      />,
    );
    expect(screen.getByRole('alert')).toHaveTextContent(
      'Microphone permission was denied.',
    );
    expect(container.querySelector('.voice-orb')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Dismiss' }));
    expect(onDismissError).toHaveBeenCalledTimes(1);
  });
});

describe('VoiceMicButton', () => {
  it('labels the button for each voice state and keeps its click handler', () => {
    const onPress = vi.fn();
    const { rerender } = render(
      <VoiceMicButton {...voiceProps({ onPress })} />,
    );
    const start = screen.getByRole('button', { name: 'Start voice input' });
    expect(start).toHaveTextContent('Voice');
    fireEvent.click(start);
    expect(onPress).toHaveBeenCalledTimes(1);

    rerender(
      <VoiceMicButton {...voiceProps({ state: 'listening', onPress })} />,
    );
    expect(
      screen.getByRole('button', { name: 'Send voice recording' }),
    ).toHaveTextContent('Send voice');

    rerender(
      <VoiceMicButton {...voiceProps({ state: 'thinking', onPress })} />,
    );
    expect(
      screen.getByRole('button', { name: 'Interrupt and speak again' }),
    ).toHaveTextContent('Interrupt');
  });

  it('disables the button with a reason when voice is unavailable', () => {
    render(
      <VoiceMicButton
        {...voiceProps({
          canUseVoice: false,
          unavailableReason: 'Speech-to-text is not configured.',
        })}
      />,
    );
    const button = screen.getByRole('button', { name: 'Voice input unavailable' });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute('title', 'Speech-to-text is not configured.');
  });
});
