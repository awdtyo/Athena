import { describe, expect, it, vi } from 'vitest';
import { VoicePlayback } from './voicePlayback';

interface FakeUtterance {
  text: string;
  lang: string;
  onend: (() => void) | null;
  onerror: (() => void) | null;
}

interface FakeAudio {
  src: string;
  onended: (() => void) | null;
  onerror: (() => void) | null;
  play: ReturnType<typeof vi.fn>;
  pause: ReturnType<typeof vi.fn>;
}

function flush(): Promise<void> {
  return new Promise((resolve) => {
    setTimeout(resolve, 0);
  });
}

function makeSpeech() {
  const utterances: FakeUtterance[] = [];
  const synth = {
    speak: vi.fn((utterance: FakeUtterance) => {
      utterances.push(utterance);
    }),
    cancel: vi.fn(),
  } as unknown as SpeechSynthesis;
  const utteranceFactory = (text: string): SpeechSynthesisUtterance =>
    ({
      text,
      lang: '',
      onend: null,
      onerror: null,
    }) as unknown as SpeechSynthesisUtterance;
  return { synth, utterances, utteranceFactory };
}

describe('VoicePlayback', () => {
  it('plays browser speech chunks sequentially and reports idle once', async () => {
    const { synth, utterances, utteranceFactory } = makeSpeech();
    const onIdle = vi.fn();
    const playback = new VoicePlayback({
      speechSynthesis: synth,
      utteranceFactory,
      onIdle,
    });

    playback.enqueue({ kind: 'browser', text: 'First sentence.' });
    playback.enqueue({ kind: 'browser', text: 'Second sentence.' });

    expect(synth.speak).toHaveBeenCalledTimes(1);
    expect(utterances[0].text).toBe('First sentence.');

    utterances[0].onend?.();
    await flush();
    expect(synth.speak).toHaveBeenCalledTimes(2);
    expect(utterances[1].text).toBe('Second sentence.');

    utterances[1].onend?.();
    await flush();
    expect(onIdle).toHaveBeenCalledTimes(1);
    expect(playback.isIdle).toBe(true);
  });

  it('cancels queued speech on stop and never plays the remaining chunk', async () => {
    const { synth, utterances, utteranceFactory } = makeSpeech();
    const onIdle = vi.fn();
    const playback = new VoicePlayback({
      speechSynthesis: synth,
      utteranceFactory,
      onIdle,
    });

    playback.enqueue({ kind: 'browser', text: 'Keep talking.' });
    playback.enqueue({ kind: 'browser', text: 'Do not play this.' });
    expect(synth.speak).toHaveBeenCalledTimes(1);

    playback.stop();
    expect(synth.cancel).toHaveBeenCalled();
    expect(onIdle).toHaveBeenCalledTimes(1);

    utterances[0].onend?.();
    await flush();
    expect(synth.speak).toHaveBeenCalledTimes(1);
  });

  it('plays server WAV chunks from an in-memory data URL', async () => {
    const audio: FakeAudio = {
      src: '',
      onended: null,
      onerror: null,
      play: vi.fn(async () => undefined),
      pause: vi.fn(),
    };
    const onIdle = vi.fn();
    const playback = new VoicePlayback({
      speechSynthesis: null,
      audioFactory: (src) => {
        audio.src = src;
        return audio as unknown as HTMLAudioElement;
      },
      onIdle,
    });

    playback.enqueue({
      kind: 'server',
      mediaType: 'audio/wav',
      audioBase64: 'c3ludGhldGlj',
    });

    expect(audio.src).toBe('data:audio/wav;base64,c3ludGhldGlj');
    expect(audio.play).toHaveBeenCalledTimes(1);

    audio.onended?.();
    await flush();
    expect(onIdle).toHaveBeenCalledTimes(1);
  });

  it('reports playback errors without throwing and still becomes idle', async () => {
    const onError = vi.fn();
    const onIdle = vi.fn();
    const playback = new VoicePlayback({
      speechSynthesis: null,
      onError,
      onIdle,
    });

    playback.enqueue({ kind: 'browser', text: 'No speech support.' });
    await flush();

    expect(onError).toHaveBeenCalledTimes(1);
    expect(onError.mock.calls[0][0]).toBeInstanceOf(Error);
    expect(onIdle).toHaveBeenCalledTimes(1);
  });

  it('reports a rejected server audio play and releases the queue', async () => {
    const onError = vi.fn();
    const onIdle = vi.fn();
    const audio = {
      onended: null,
      onerror: null,
      play: vi.fn(async () => {
        throw new Error('Autoplay blocked');
      }),
      pause: vi.fn(),
    };
    const playback = new VoicePlayback({
      speechSynthesis: null,
      audioFactory: () => audio as unknown as HTMLAudioElement,
      onError,
      onIdle,
    });

    playback.enqueue({
      kind: 'server',
      mediaType: 'audio/wav',
      audioBase64: 'AAAA',
    });
    await flush();

    expect(onError).toHaveBeenCalledTimes(1);
    expect(onIdle).toHaveBeenCalledTimes(1);
  });
});
