import { describe, expect, it, vi } from 'vitest';
import { consumeShareTarget } from './shareTarget';
import {
  prepareImageFile,
  scaledDimensions,
  validateImageFile,
} from './imageAttach';

function fakeFile(type = 'image/jpeg', size = 120) {
  return new File([new Uint8Array(size)], 'photo.dat', { type });
}

describe('Phase 4 share target helper', () => {
  it('reads shared query params and strips them from the URL', () => {
    const replaceState = vi.fn();
    const result = consumeShareTarget(
      {
        pathname: '/',
        search: '?title=Note&text=Hello+world&url=https%3A%2F%2Fexample.test&keep=1',
        hash: '#chat',
      } as Pick<Location, 'pathname' | 'search' | 'hash'>,
      { replaceState } as unknown as Pick<History, 'replaceState'>,
    );
    expect(result).toMatchObject({
      title: 'Note',
      text: 'Hello world',
      url: 'https://example.test',
    });
    expect(result?.prefill).toContain('Hello world');
    expect(replaceState).toHaveBeenCalledWith({}, '', '/?keep=1#chat');
    expect(
      consumeShareTarget(
        { pathname: '/', search: '', hash: '' } as Pick<Location, 'pathname' | 'search' | 'hash'>,
        { replaceState } as unknown as Pick<History, 'replaceState'>,
      ),
    ).toBeNull();
  });
});

describe('Phase 4 image attachment helper', () => {
  it('downscales to at most 1600px and validates file types', () => {
    expect(scaledDimensions(3200, 1600)).toEqual({ width: 1600, height: 800 });
    expect(scaledDimensions(1200, 900)).toEqual({ width: 1200, height: 900 });
    expect(validateImageFile(fakeFile('image/png'))).toBe('image/png');
    expect(() => validateImageFile(fakeFile('image/gif'))).toThrow(
      /JPEG and PNG/,
    );
    expect(() => validateImageFile(fakeFile('image/jpeg', 0))).toThrow(/empty/);
  });

  it('re-encodes through a canvas and strips metadata', async () => {
    const context = { drawImage: vi.fn() };
    const canvas = {
      width: 0,
      height: 0,
      getContext: vi.fn(() => context),
      toBlob: vi.fn((callback: BlobCallback, type?: string) => {
        callback(new Blob([new Uint8Array([1, 2, 3])], { type: type ?? 'image/jpeg' }));
      }),
    } as unknown as HTMLCanvasElement;
    const close = vi.fn();
    const prepared = await prepareImageFile(fakeFile('image/jpeg'), {
      decode: async () => ({
        width: 4000,
        height: 2000,
        source: {} as CanvasImageSource,
        close,
      }),
      createCanvas: () => canvas,
    });
    expect(prepared.width).toBe(1600);
    expect(prepared.height).toBe(800);
    expect(prepared.mimeType).toBe('image/jpeg');
    expect(Array.from(prepared.bytes)).toEqual([1, 2, 3]);
    expect(close).toHaveBeenCalled();
    expect(canvas.getContext).toHaveBeenCalledWith('2d');
  });
});
