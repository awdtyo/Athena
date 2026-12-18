import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  BrowserVoiceRecorder,
  DemoVoiceRecorder,
  VoiceCaptureError,
  getVoiceCaptureSupport,
  voiceCaptureErrorMessage,
} from './voiceRecorder';

type FakeRecorderState = 'inactive' | 'recording';

class FakeMediaRecorder {
  static isTypeSupported = vi.fn(() => true);

  state: FakeRecorderState = 'inactive';
  mimeType: string;
  ondataavailable: ((event: { data: Blob }) => void) | null = null;
  onstop: (() => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(
    public stream: MediaStream,
    options?: { mimeType?: string },
  ) {
    this.mimeType = options?.mimeType ?? 'audio/webm';
  }

  start = vi.fn(() => {
    this.state = 'recording';
    this.emitChunk();
  });

  stop = vi.fn(() => {
    this.state = 'inactive';
    this.emitChunk();
    this.onstop?.();
  });

  private emitChunk(): void {
    this.ondataavailable?.({
      data: new Blob(['synthetic-recording'], { type: this.mimeType }),
    });
  }
}

function installCaptureEnvironment() {
  const stopTrack = vi.fn();
  const stream = {
    getTracks: () => [{ stop: stopTrack }],
  } as unknown as MediaStream;
  const getUserMedia = vi.fn(async () => stream);
  Object.defineProperty(navigator, 'mediaDevices', {
    configurable: true,
    value: { getUserMedia },
  });
  vi.stubGlobal('MediaRecorder', FakeMediaRecorder);
  return { getUserMedia, stopTrack };
}

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  Object.defineProperty(navigator, 'mediaDevices', {
    configurable: true,
    value: undefined,
  });
});

describe('browser voice recorder', () => {
  it('does not request the microphone until start is called explicitly', async () => {
    const { getUserMedia, stopTrack } = installCaptureEnvironment();
    const recorder = new BrowserVoiceRecorder({ maxDurationMs: 5000 });

    expect(recorder.kind).toBe('browser');
    expect(getUserMedia).not.toHaveBeenCalled();

    await recorder.start();
    expect(getUserMedia).toHaveBeenCalledTimes(1);
    expect(getUserMedia).toHaveBeenCalledWith({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
      video: false,
    });

    const blob = await recorder.stop();
    expect(blob.size).toBeGreaterThan(0);
    expect(blob.type).toMatch(/^audio\/webm/);
    expect(stopTrack).toHaveBeenCalledTimes(1);
  });

  it('reports a clear message when microphone permission is denied', async () => {
    const getUserMedia = vi.fn(async () => {
      throw Object.assign(new Error('Permission denied'), {
        name: 'NotAllowedError',
      });
    });
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia },
    });
    vi.stubGlobal('MediaRecorder', FakeMediaRecorder);
    const recorder = new BrowserVoiceRecorder();

    await expect(recorder.start()).rejects.toBeInstanceOf(VoiceCaptureError);
    await expect(recorder.start()).rejects.toThrow(/permission was denied/i);
    expect(voiceCaptureErrorMessage({ name: 'NotAllowedError' })).toMatch(
      /permission was denied/i,
    );
    expect(voiceCaptureErrorMessage({ name: 'NotFoundError' })).toMatch(
      /No microphone was found/i,
    );
  });

  it('stops itself at the maximum duration and still returns the recording', async () => {
    installCaptureEnvironment();
    vi.useFakeTimers();
    const onAutoStop = vi.fn();
    const recorder = new BrowserVoiceRecorder({
      maxDurationMs: 1200,
      callbacks: { onAutoStop },
    });

    await recorder.start();
    vi.advanceTimersByTime(1200);

    expect(onAutoStop).toHaveBeenCalledTimes(1);
    const blob = await recorder.stop();
    expect(blob.size).toBeGreaterThan(0);
  });

  it('releases the microphone when cancelled without producing audio', async () => {
    const { stopTrack } = installCaptureEnvironment();
    const recorder = new BrowserVoiceRecorder();

    await recorder.start();
    await recorder.cancel();

    expect(stopTrack).toHaveBeenCalledTimes(1);
    await expect(recorder.stop()).rejects.toThrow(/No active recording/i);
  });

  it('reports unsupported capture outside a secure context', () => {
    const original = window.isSecureContext;
    Object.defineProperty(window, 'isSecureContext', {
      configurable: true,
      value: false,
    });

    expect(getVoiceCaptureSupport()).toEqual({
      supported: false,
      reason: expect.stringMatching(/secure context/i),
    });

    Object.defineProperty(window, 'isSecureContext', {
      configurable: true,
      value: original,
    });
  });
});

describe('demo voice recorder', () => {
  it('returns a synthetic audio blob only after an explicit stop', async () => {
    const recorder = new DemoVoiceRecorder();
    expect(recorder.kind).toBe('synthetic');

    await recorder.start();
    const blob = await recorder.stop();
    expect(blob.type).toBe('audio/webm');
    expect(blob.size).toBeGreaterThan(0);
  });

  it('auto-stops at the configured limit and can be cancelled', async () => {
    vi.useFakeTimers();
    const onAutoStop = vi.fn();
    const recorder = new DemoVoiceRecorder({
      maxDurationMs: 800,
      callbacks: { onAutoStop },
    });

    await recorder.start();
    vi.advanceTimersByTime(800);
    expect(onAutoStop).toHaveBeenCalledTimes(1);
    await expect(recorder.stop()).resolves.toBeInstanceOf(Blob);

    const cancelled = new DemoVoiceRecorder({ maxDurationMs: 800 });
    await cancelled.start();
    await cancelled.cancel();
    expect(cancelled.wasCancelled).toBe(true);
    await expect(cancelled.stop()).rejects.toThrow(/No active recording/i);
  });
});
