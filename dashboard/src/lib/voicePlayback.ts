export type VoicePlaybackItem =
  | { kind: 'browser'; text: string; voice?: string }
  | { kind: 'server'; mediaType: string; audioBase64: string };

export interface VoicePlaybackOptions {
  onIdle?: () => void;
  onError?: (error: Error) => void;
  /** Test seam; defaults to the browser SpeechSynthesis API. */
  speechSynthesis?: SpeechSynthesis | null;
  utteranceFactory?: (text: string) => SpeechSynthesisUtterance;
  audioFactory?: (src: string) => HTMLAudioElement;
}

function defaultSpeechSynthesis(): SpeechSynthesis | null {
  if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
    return null;
  }
  return window.speechSynthesis ?? null;
}

function defaultUtterance(text: string): SpeechSynthesisUtterance {
  if (typeof SpeechSynthesisUtterance === 'undefined') {
    throw new Error('Speech synthesis is not supported in this browser.');
  }
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.lang = 'en-US';
  return utterance;
}

function defaultAudio(src: string): HTMLAudioElement {
  return new Audio(src);
}

/**
 * Sequential playback queue for browser speechSynthesis and server WAV chunks.
 * Nothing is retained after playback; stop() cancels both speech and queued audio.
 */
export class VoicePlayback {
  private readonly options: VoicePlaybackOptions;
  private readonly speechSynthesis: SpeechSynthesis | null;
  private readonly utteranceFactory: (text: string) => SpeechSynthesisUtterance;
  private readonly audioFactory: (src: string) => HTMLAudioElement;
  private queue: VoicePlaybackItem[] = [];
  private generation = 0;
  private playing = false;
  private disposed = false;
  private cancelCurrent: (() => void) | null = null;

  constructor(options: VoicePlaybackOptions = {}) {
    this.options = options;
    this.speechSynthesis =
      options.speechSynthesis === undefined
        ? defaultSpeechSynthesis()
        : options.speechSynthesis;
    this.utteranceFactory = options.utteranceFactory ?? defaultUtterance;
    this.audioFactory = options.audioFactory ?? defaultAudio;
  }

  get isIdle(): boolean {
    return !this.playing && this.queue.length === 0;
  }

  enqueue(item: VoicePlaybackItem): void {
    if (this.disposed) {
      return;
    }
    this.queue.push(item);
    if (!this.playing) {
      void this.playNext();
    }
  }

  stop(): void {
    const wasActive = this.playing || this.queue.length > 0;
    this.generation += 1;
    this.queue = [];
    const cancel = this.cancelCurrent;
    this.cancelCurrent = null;
    cancel?.();
    try {
      this.speechSynthesis?.cancel();
    } catch {
      // Cancellation is best-effort.
    }
    this.playing = false;
    if (wasActive) {
      this.options.onIdle?.();
    }
  }

  dispose(): void {
    this.disposed = true;
    this.generation += 1;
    this.queue = [];
    const cancel = this.cancelCurrent;
    this.cancelCurrent = null;
    cancel?.();
    try {
      this.speechSynthesis?.cancel();
    } catch {
      // Cancellation is best-effort.
    }
    this.playing = false;
  }

  private async playNext(): Promise<void> {
    if (this.disposed || this.playing) {
      return;
    }
    if (this.queue.length === 0) {
      this.options.onIdle?.();
      return;
    }
    this.playing = true;
    const generation = this.generation;
    while (
      generation === this.generation &&
      !this.disposed &&
      this.queue.length > 0
    ) {
      const item = this.queue.shift() as VoicePlaybackItem;
      try {
        await this.playItem(item, generation);
      } catch (error) {
        if (generation === this.generation) {
          const playbackError =
            error instanceof Error
              ? error
              : new Error('Spoken audio could not be played.');
          this.options.onError?.(playbackError);
        }
      }
    }
    if (generation !== this.generation) {
      return;
    }
    this.playing = false;
    this.cancelCurrent = null;
    this.options.onIdle?.();
  }

  private playItem(item: VoicePlaybackItem, generation: number): Promise<void> {
    if (item.kind === 'browser') {
      return this.playBrowserSpeech(item.text, generation);
    }
    return this.playServerAudio(item.mediaType, item.audioBase64, generation);
  }

  private playBrowserSpeech(text: string, generation: number): Promise<void> {
    return new Promise<void>((resolve, reject) => {
      const synth = this.speechSynthesis;
      if (!synth) {
        reject(new Error('Speech playback is not supported in this browser.'));
        return;
      }
      let settled = false;
      const finish = (error?: Error) => {
        if (settled) {
          return;
        }
        settled = true;
        this.cancelCurrent = null;
        if (generation !== this.generation) {
          resolve();
          return;
        }
        if (error) {
          reject(error);
        } else {
          resolve();
        }
      };
      let utterance: SpeechSynthesisUtterance;
      try {
        utterance = this.utteranceFactory(text);
      } catch (error) {
        reject(
          error instanceof Error
            ? error
            : new Error('Speech playback is not supported in this browser.'),
        );
        return;
      }
      utterance.onend = () => finish();
      utterance.onerror = () => finish(new Error('Spoken audio could not be played.'));
      this.cancelCurrent = () => {
        try {
          synth.cancel();
        } catch {
          // Cancellation is best-effort.
        }
        finish();
      };
      try {
        synth.cancel();
        synth.speak(utterance);
      } catch {
        finish(new Error('Spoken audio could not be played.'));
      }
    });
  }

  private playServerAudio(
    mediaType: string,
    audioBase64: string,
    generation: number,
  ): Promise<void> {
    return new Promise<void>((resolve, reject) => {
      let settled = false;
      const finish = (error?: Error) => {
        if (settled) {
          return;
        }
        settled = true;
        this.cancelCurrent = null;
        if (generation !== this.generation) {
          resolve();
          return;
        }
        if (error) {
          reject(error);
        } else {
          resolve();
        }
      };
      let audio: HTMLAudioElement;
      try {
        audio = this.audioFactory(`data:${mediaType};base64,${audioBase64}`);
      } catch {
        reject(new Error('Spoken audio could not be played.'));
        return;
      }
      audio.onended = () => finish();
      audio.onerror = () => finish(new Error('Spoken audio could not be played.'));
      this.cancelCurrent = () => {
        try {
          audio.pause();
        } catch {
          // Pause is best-effort.
        }
        finish();
      };
      try {
        const playResult = audio.play();
        if (playResult && typeof playResult.catch === 'function') {
          playResult.catch(() => {
            finish(new Error('Spoken audio could not be played.'));
          });
        }
      } catch {
        finish(new Error('Spoken audio could not be played.'));
      }
    });
  }
}
