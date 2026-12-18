import type { DashboardMode } from '../api/types';

export interface VoiceRecorderCallbacks {
  /** Normalized input level in the range 0..1 for a lightweight meter. */
  onLevel?: (level: number) => void;
  /** Called when the recorder stops itself at the maximum duration or VAD. */
  onAutoStop?: () => void;
}

export interface VoiceRecorder {
  readonly kind: 'browser' | 'synthetic';
  start(): Promise<void>;
  stop(): Promise<Blob>;
  cancel(): Promise<void>;
  dispose(): void;
}

export interface VoiceCaptureSupport {
  supported: boolean;
  reason: string | null;
}

export interface VoiceRecorderOptions {
  maxDurationMs?: number;
  /** Optional silence-based auto-stop. Disabled when 0 (push-to-talk default). */
  vadSilenceMs?: number;
  vadThreshold?: number;
  callbacks?: VoiceRecorderCallbacks;
}

export const DEFAULT_MAX_RECORDING_SECONDS = 60;
const LEVEL_INTERVAL_MS = 100;
const PREFERRED_MIME_TYPES = [
  'audio/webm;codecs=opus',
  'audio/webm',
  'audio/ogg;codecs=opus',
  'audio/mp4',
];

export class VoiceCaptureError extends Error {
  constructor(message: string) {
    super(message);
    this.name = 'VoiceCaptureError';
  }
}

function abortError(): Error {
  const error = new Error('The voice capture was cancelled.');
  error.name = 'AbortError';
  return error;
}

export function getVoiceCaptureSupport(): VoiceCaptureSupport {
  if (typeof window === 'undefined' || typeof navigator === 'undefined') {
    return {
      supported: false,
      reason: 'Voice input is only available in the browser.',
    };
  }
  const secureContext =
    typeof window.isSecureContext === 'boolean'
      ? window.isSecureContext
      : window.location.protocol === 'https:' ||
        ['localhost', '127.0.0.1', '[::1]', '::1'].includes(
          window.location.hostname,
        );
  if (!secureContext) {
    return {
      supported: false,
      reason:
        'Microphone access requires a secure context. Open ATHENA over HTTPS (for example a Tailscale Serve URL) or on http://127.0.0.1.',
    };
  }
  if (
    typeof navigator.mediaDevices?.getUserMedia !== 'function' ||
    typeof MediaRecorder === 'undefined'
  ) {
    return {
      supported: false,
      reason:
        'This browser does not support microphone recording. Use a recent browser over localhost or HTTPS.',
    };
  }
  return { supported: true, reason: null };
}

export function voiceCaptureErrorMessage(error: unknown): string {
  if (error instanceof VoiceCaptureError) {
    return error.message;
  }
  const name =
    typeof error === 'object' && error !== null && 'name' in error
      ? String((error as { name?: unknown }).name ?? '')
      : '';
  if (name === 'NotAllowedError' || name === 'SecurityError') {
    return 'Microphone permission was denied. Allow microphone access in the browser to use voice input.';
  }
  if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
    return 'No microphone was found on this device.';
  }
  if (name === 'NotReadableError' || name === 'TrackStartError') {
    return 'The microphone is busy or unavailable right now.';
  }
  if (name === 'AbortError') {
    return 'Voice capture was cancelled.';
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return 'Could not start microphone capture.';
}

function chooseMimeType(): string | undefined {
  if (
    typeof MediaRecorder === 'undefined' ||
    typeof MediaRecorder.isTypeSupported !== 'function'
  ) {
    return undefined;
  }
  for (const type of PREFERRED_MIME_TYPES) {
    try {
      if (MediaRecorder.isTypeSupported(type)) {
        return type;
      }
    } catch {
      // Continue checking the next candidate.
    }
  }
  return undefined;
}

interface AudioGraph {
  context: AudioContext;
  source: MediaStreamAudioSourceNode;
  analyser: AnalyserNode;
}

export class BrowserVoiceRecorder implements VoiceRecorder {
  readonly kind = 'browser' as const;
  private readonly maxDurationMs: number;
  private readonly vadSilenceMs: number;
  private readonly vadThreshold: number;
  private readonly callbacks: VoiceRecorderCallbacks;

  private stream: MediaStream | null = null;
  private recorder: MediaRecorder | null = null;
  private chunks: Blob[] = [];
  private audioGraph: AudioGraph | null = null;
  private levelTimer: number | null = null;
  private maxTimer: number | null = null;
  private silenceStartedAt: number | null = null;
  private stopPromise: Promise<Blob> | null = null;
  private started = false;
  private cancelled = false;
  private disposed = false;
  private autoStopped = false;

  constructor(options: VoiceRecorderOptions = {}) {
    this.maxDurationMs =
      options.maxDurationMs ?? DEFAULT_MAX_RECORDING_SECONDS * 1000;
    this.vadSilenceMs = options.vadSilenceMs ?? 0;
    this.vadThreshold = options.vadThreshold ?? 0.015;
    this.callbacks = options.callbacks ?? {};
  }

  private releaseMedia(): void {
    if (this.maxTimer !== null) {
      window.clearTimeout(this.maxTimer);
      this.maxTimer = null;
    }
    if (this.levelTimer !== null) {
      window.clearInterval(this.levelTimer);
      this.levelTimer = null;
    }
    if (this.audioGraph) {
      try {
        this.audioGraph.source.disconnect();
        this.audioGraph.analyser.disconnect();
        void this.audioGraph.context.close();
      } catch {
        // Audio graph teardown is best-effort.
      }
      this.audioGraph = null;
    }
    if (this.stream) {
      for (const track of this.stream.getTracks()) {
        try {
          track.stop();
        } catch {
          // Ignore track teardown errors.
        }
      }
      this.stream = null;
    }
  }

  private startLevelMeter(stream: MediaStream): void {
    const AudioContextCtor =
      typeof window !== 'undefined'
        ? window.AudioContext ??
          (window as typeof window & { webkitAudioContext?: typeof AudioContext })
            .webkitAudioContext
        : undefined;
    if (!AudioContextCtor) {
      return;
    }
    try {
      const context = new AudioContextCtor();
      const source = context.createMediaStreamSource(stream);
      const analyser = context.createAnalyser();
      analyser.fftSize = 512;
      source.connect(analyser);
      this.audioGraph = { context, source, analyser };
      const samples = new Uint8Array(analyser.fftSize);
      this.levelTimer = window.setInterval(() => {
        if (!this.audioGraph) {
          return;
        }
        const { analyser: current } = this.audioGraph;
        current.getByteTimeDomainData(samples);
        let sumSquares = 0;
        for (const sample of samples) {
          const normalized = (sample - 128) / 128;
          sumSquares += normalized * normalized;
        }
        const rms = Math.sqrt(sumSquares / samples.length);
        const level = Math.min(1, Math.round(rms * 600) / 100);
        this.callbacks.onLevel?.(level);
        if (this.vadSilenceMs > 0) {
          if (rms < this.vadThreshold) {
            this.silenceStartedAt ??= Date.now();
            if (Date.now() - this.silenceStartedAt >= this.vadSilenceMs) {
              this.silenceStartedAt = null;
              this.triggerAutoStop();
            }
          } else {
            this.silenceStartedAt = null;
          }
        }
      }, LEVEL_INTERVAL_MS);
    } catch {
      // Level metering is optional; capture continues without it.
    }
  }

  async start(): Promise<void> {
    if (this.started) {
      throw new VoiceCaptureError('Voice capture has already started.');
    }
    if (this.disposed) {
      throw new VoiceCaptureError('Voice capture is no longer available.');
    }
    this.cancelled = false;
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
        video: false,
      });
    } catch (error) {
      throw new VoiceCaptureError(voiceCaptureErrorMessage(error));
    }
    if (this.cancelled || this.disposed) {
      for (const track of stream.getTracks()) {
        track.stop();
      }
      throw abortError();
    }
    this.stream = stream;

    const mimeType = chooseMimeType();
    let recorder: MediaRecorder;
    try {
      recorder = mimeType
        ? new MediaRecorder(stream, { mimeType })
        : new MediaRecorder(stream);
    } catch (error) {
      this.releaseMedia();
      throw new VoiceCaptureError(
        error instanceof Error
          ? 'This browser could not start audio recording.'
          : 'This browser could not start audio recording.',
      );
    }
    this.recorder = recorder;
    this.chunks = [];
    this.stopPromise = null;
    this.autoStopped = false;
    this.silenceStartedAt = null;
    recorder.ondataavailable = (event) => {
      if (event.data && event.data.size > 0) {
        this.chunks.push(event.data);
      }
    };
    try {
      recorder.start();
    } catch {
      this.releaseMedia();
      throw new VoiceCaptureError('This browser could not start audio recording.');
    }
    this.started = true;
    this.startLevelMeter(stream);
    this.maxTimer = window.setTimeout(() => {
      this.triggerAutoStop();
    }, this.maxDurationMs);
  }

  private triggerAutoStop(): void {
    if (!this.started || this.autoStopped || this.stopPromise) {
      return;
    }
    this.autoStopped = true;
    // Stop the recorder and release the microphone immediately even if the
    // caller handles onAutoStop asynchronously.
    void this.stop().catch(() => {
      // The caller receives the same rejection when it calls stop().
    });
    this.callbacks.onAutoStop?.();
  }

  stop(): Promise<Blob> {
    if (this.stopPromise) {
      return this.stopPromise;
    }
    if (!this.recorder || !this.started) {
      return Promise.reject(new VoiceCaptureError('No active recording.'));
    }
    const recorder = this.recorder;
    this.stopPromise = new Promise<Blob>((resolve, reject) => {
      const finish = () => {
        const type =
          recorder.mimeType ||
          this.chunks[0]?.type ||
          'audio/webm';
        const blob = new Blob(this.chunks, { type });
        this.releaseMedia();
        this.recorder = null;
        this.started = false;
        if (blob.size === 0) {
          reject(new VoiceCaptureError('No audio was recorded. Try speaking again.'));
        } else {
          resolve(blob);
        }
      };
      recorder.onerror = () => {
        this.releaseMedia();
        this.recorder = null;
        this.started = false;
        reject(new VoiceCaptureError('Audio recording failed.'));
      };
      recorder.onstop = finish;
      try {
        if (recorder.state === 'inactive') {
          finish();
        } else {
          recorder.stop();
        }
      } catch {
        this.releaseMedia();
        this.recorder = null;
        this.started = false;
        reject(new VoiceCaptureError('Audio recording could not be stopped cleanly.'));
      }
    });
    return this.stopPromise;
  }

  async cancel(): Promise<void> {
    this.cancelled = true;
    const recorder = this.recorder;
    if (recorder) {
      recorder.ondataavailable = null;
      recorder.onstop = null;
      recorder.onerror = null;
      try {
        if (recorder.state !== 'inactive') {
          recorder.stop();
        }
      } catch {
        // Ignore stop errors while cancelling.
      }
    }
    this.releaseMedia();
    this.recorder = null;
    this.chunks = [];
    this.started = false;
    this.stopPromise = null;
  }

  dispose(): void {
    this.disposed = true;
    void this.cancel();
  }
}

export class DemoVoiceRecorder implements VoiceRecorder {
  readonly kind = 'synthetic' as const;
  private readonly maxDurationMs: number;
  private readonly callbacks: VoiceRecorderCallbacks;
  private active = false;
  private cancelled = false;
  private stopped = false;
  private levelTimer: number | null = null;
  private maxTimer: number | null = null;
  private stopPromise: Promise<Blob> | null = null;

  constructor(options: VoiceRecorderOptions = {}) {
    this.maxDurationMs =
      options.maxDurationMs ?? DEFAULT_MAX_RECORDING_SECONDS * 1000;
    this.callbacks = options.callbacks ?? {};
  }

  private cleanup(): void {
    if (this.levelTimer !== null) {
      window.clearInterval(this.levelTimer);
      this.levelTimer = null;
    }
    if (this.maxTimer !== null) {
      window.clearTimeout(this.maxTimer);
      this.maxTimer = null;
    }
    this.active = false;
  }

  async start(): Promise<void> {
    if (this.active) {
      throw new VoiceCaptureError('Voice capture has already started.');
    }
    this.active = true;
    this.cancelled = false;
    this.stopped = false;
    this.stopPromise = null;
    let tick = 0;
    this.callbacks.onLevel?.(0.25);
    this.levelTimer = window.setInterval(() => {
      tick += 1;
      const level = tick % 2 === 0 ? 0.42 : 0.28;
      this.callbacks.onLevel?.(level);
    }, LEVEL_INTERVAL_MS);
    this.maxTimer = window.setTimeout(() => {
      if (!this.active) {
        return;
      }
      if (!this.stopPromise) {
        this.stopPromise = Promise.resolve(this.buildBlob());
      }
      this.stopped = true;
      this.cleanup();
      this.callbacks.onAutoStop?.();
    }, this.maxDurationMs);
  }

  private buildBlob(): Blob {
    return new Blob(['synthetic-demo-audio'], { type: 'audio/webm' });
  }

  stop(): Promise<Blob> {
    if (this.stopPromise) {
      return this.stopPromise;
    }
    if (!this.active) {
      return Promise.reject(new VoiceCaptureError('No active recording.'));
    }
    this.stopped = true;
    this.cleanup();
    this.stopPromise = Promise.resolve(this.buildBlob());
    return this.stopPromise;
  }

  async cancel(): Promise<void> {
    this.cancelled = true;
    this.stopped = true;
    this.cleanup();
    this.stopPromise = null;
  }

  dispose(): void {
    void this.cancel();
  }

  get wasCancelled(): boolean {
    return this.cancelled;
  }

  get wasStopped(): boolean {
    return this.stopped;
  }
}

export function createVoiceRecorder(
  mode: DashboardMode,
  options: VoiceRecorderOptions = {},
): VoiceRecorder {
  if (mode === 'demo') {
    return new DemoVoiceRecorder(options);
  }
  return new BrowserVoiceRecorder(options);
}
