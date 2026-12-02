import * as THREE from 'three';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { MotionAudio } from './motionAudio';
import { MotionPlayer, type PreparedPart } from './motionProgram';

const rpcCallMock = vi.fn();

vi.mock('../rpc/client', () => ({
  call: (...args: unknown[]) => rpcCallMock(...args),
}));

interface FakeSourceNode {
  buffer: AudioBuffer | null;
  playbackRate: { value: number };
  loop: boolean;
  loopStart: number;
  loopEnd: number;
  connect: ReturnType<typeof vi.fn>;
  disconnect: ReturnType<typeof vi.fn>;
  start: ReturnType<typeof vi.fn>;
  stop: ReturnType<typeof vi.fn>;
}

interface FakeGainNode {
  gain: { value: number };
  connect: ReturnType<typeof vi.fn>;
  disconnect: ReturnType<typeof vi.fn>;
}

class FakeAudioContext {
  static instances: FakeAudioContext[] = [];
  static initialState: AudioContextState = 'suspended';

  state: AudioContextState = FakeAudioContext.initialState;
  currentTime = 0;
  readonly destination = {} as AudioDestinationNode;
  readonly sources: FakeSourceNode[] = [];
  readonly gains: FakeGainNode[] = [];

  readonly resume = vi.fn(async () => {
    this.state = 'running';
  });

  readonly close = vi.fn(async () => {
    this.state = 'closed';
  });

  readonly decodeAudioData = vi.fn(async (raw: ArrayBuffer) => {
    const duration = new DataView(raw).byteLength >= 8 ? new DataView(raw).getFloat64(0, true) : 4;
    return { duration } as AudioBuffer;
  });

  constructor() {
    FakeAudioContext.instances.push(this);
  }

  createBufferSource(): AudioBufferSourceNode {
    const node: FakeSourceNode = {
      buffer: null,
      playbackRate: { value: 1 },
      loop: false,
      loopStart: 0,
      loopEnd: 0,
      connect: vi.fn(),
      disconnect: vi.fn(),
      start: vi.fn(),
      stop: vi.fn(),
    };
    this.sources.push(node);
    return node as unknown as AudioBufferSourceNode;
  }

  createGain(): GainNode {
    const gain: FakeGainNode = {
      gain: { value: 1 },
      connect: vi.fn(),
      disconnect: vi.fn(),
    };
    this.gains.push(gain);
    return gain as unknown as GainNode;
  }
}

function makeEncodedDurationBuffer(durationSec: number): ArrayBuffer {
  const buf = new ArrayBuffer(8);
  new DataView(buf).setFloat64(0, durationSec, true);
  return buf;
}

function makePart(
  file: string,
  at: number,
  length: number,
  extras: Partial<PreparedPart> = {},
): PreparedPart {
  const track = new THREE.NumberKeyframeTrack('.position[x]', [0, length], [0, 1]);
  const clip = new THREE.AnimationClip(file, length, [track]);
  return {
    file,
    at,
    length,
    offset: 0,
    speed: 1,
    fade: 0,
    camera: [],
    body: clip,
    ...extras,
  };
}

async function flushAsync(): Promise<void> {
  for (let i = 0; i < 6; i++) {
    await Promise.resolve();
  }
}

describe('MotionAudio', () => {
  const originalAudioContext = globalThis.AudioContext;
  const originalFetch = globalThis.fetch;
  const originalWindowDesc = Object.getOwnPropertyDescriptor(globalThis, 'window');
  const originalNavigatorDesc = Object.getOwnPropertyDescriptor(globalThis, 'navigator');
  let hasBeenActive = false;

  beforeEach(() => {
    FakeAudioContext.instances = [];
    FakeAudioContext.initialState = 'suspended';
    hasBeenActive = false;
    rpcCallMock.mockReset();
    rpcCallMock.mockImplementation(async (_method: string, params: { file: string }) => ({
      rootId: 'warfarin-motion',
      relativePath: params.file,
    }));
    Object.defineProperty(globalThis, 'window', {
      configurable: true,
      value: new EventTarget(),
    });
    globalThis.AudioContext = FakeAudioContext as unknown as typeof AudioContext;
    globalThis.fetch = vi.fn(async () => ({
      ok: true,
      status: 200,
      arrayBuffer: async () => makeEncodedDurationBuffer(5),
    })) as unknown as typeof fetch;

    const baseNav = globalThis.navigator ?? {};
    Object.defineProperty(globalThis, 'navigator', {
      configurable: true,
      value: Object.create(baseNav, {
        userActivation: {
          configurable: true,
          get: () => ({ hasBeenActive, isActive: hasBeenActive }),
        },
      }),
    });
  });

  afterEach(() => {
    globalThis.AudioContext = originalAudioContext;
    globalThis.fetch = originalFetch;
    if (originalWindowDesc) {
      Object.defineProperty(globalThis, 'window', originalWindowDesc);
    } else {
      Reflect.deleteProperty(globalThis, 'window');
    }
    if (originalNavigatorDesc) {
      Object.defineProperty(globalThis, 'navigator', originalNavigatorDesc);
    }
  });

  it('auto-unlocks on mount and default configure() when prior page navigation activated the document', async () => {
    hasBeenActive = true;
    const audio = new MotionAudio();
    audio.configure(false, 'CN', 0.8);
    await flushAsync();

    expect(FakeAudioContext.instances).toHaveLength(1);
    const ctx = FakeAudioContext.instances[0];
    expect(ctx.resume).toHaveBeenCalled();
    expect(ctx.state).toBe('running');

    const actor = new THREE.Group();
    const player = new MotionPlayer(
      {
        parts: [
          makePart('overview_start.glb', 0, 10.7, {
            track: { versions: [{ file: '425a5f35e9dafaf5.m4a' }] },
            sounds: [
              {
                time: 0,
                delay: 0.05,
                voice: {
                  languages: {
                    CN: [{ sounds: ['ea39e7b7cd7a2db5.m4a'], volume: 0.7 }],
                    JP: [{ sounds: ['1111222233334444.m4a'], volume: 0.9 }],
                  },
                },
              },
            ],
          }),
          makePart('overview_idle.glb', 10.7, 2.5),
        ],
        loop: true,
        loopTail: true,
      },
      actor,
    );

    player.seek(0.1);
    audio.tick(player);
    await flushAsync();

    ctx.currentTime = 0.116;
    player.tick(0.016);
    audio.tick(player);

    expect(rpcCallMock).toHaveBeenCalledWith('viewer.motionAsset', {
      kind: 'audio',
      file: '425a5f35e9dafaf5.m4a',
    });
    expect(rpcCallMock).toHaveBeenCalledWith('viewer.motionAsset', {
      kind: 'audio',
      file: 'ea39e7b7cd7a2db5.m4a',
    });
    expect(ctx.sources).toHaveLength(2);
    expect(ctx.gains[0].gain.value).toBeCloseTo(0.8);
    expect(ctx.gains[1].gain.value).toBeCloseTo(0.7 * 0.8);

    // Live volume update adjusts active gain nodes without restarting sources.
    audio.configure(false, 'CN', 0.5);
    expect(ctx.gains[0].gain.value).toBeCloseTo(0.5);
    expect(ctx.gains[1].gain.value).toBeCloseTo(0.35);

    // Entering repeated idle tail silences part-0 entrance cues.
    player.tick(13.5);
    ctx.currentTime += 13.5;
    audio.tick(player);
    expect(ctx.sources[0].stop).toHaveBeenCalled();
    expect(ctx.sources[1].stop).toHaveBeenCalled();

    player.dispose();
    audio.dispose();
  });

  it('preloads raw audio before user gesture and decodes immediately on pointerup/click unlock', async () => {
    hasBeenActive = false;
    const audio = new MotionAudio();
    expect(FakeAudioContext.instances).toHaveLength(0);

    const actor = new THREE.Group();
    const player = new MotionPlayer(
      {
        parts: [
          makePart('skill.glb', 0, 3, {
            track: { versions: [{ file: 'f0ab6a0f0bdc7688.m4a' }] },
          }),
        ],
        loop: false,
        loopTail: false,
      },
      actor,
    );

    // Tick before user gesture still binds cues and preloads raw bytes via viewer.motionAsset.
    player.seek(0.1);
    audio.tick(player);
    await flushAsync();
    expect(rpcCallMock).toHaveBeenCalledTimes(1);
    expect(FakeAudioContext.instances).toHaveLength(0);

    // WebKitGTK/WebView user gesture via pointerup unlocks AudioContext and decodes preloaded bytes.
    hasBeenActive = true;
    window.dispatchEvent(new Event('pointerup'));
    await flushAsync();

    expect(FakeAudioContext.instances).toHaveLength(1);
    const ctx = FakeAudioContext.instances[0];
    expect(ctx.decodeAudioData).toHaveBeenCalledTimes(1);

    ctx.currentTime = 0.2;
    player.tick(0.016);
    audio.tick(player);
    expect(ctx.sources).toHaveLength(1);
    expect(ctx.sources[0].start).toHaveBeenCalledTimes(1);

    // 2x playback speed tolerates minor hardware clock quantum jitter without killing the source.
    player.speed = 2;
    audio.tick(player);
    expect(ctx.sources[0].stop).toHaveBeenCalledTimes(1);
    expect(ctx.sources).toHaveLength(2);

    player.tick(0.033);
    ctx.currentTime += 0.08;
    audio.tick(player);
    expect(ctx.sources[1].stop).not.toHaveBeenCalled();

    player.dispose();
    audio.dispose();
  });

  it('switches voice language on the fly and loads the newly selected language cues', async () => {
    hasBeenActive = true;
    const audio = new MotionAudio();
    await flushAsync();

    const actor = new THREE.Group();
    const player = new MotionPlayer(
      {
        parts: [
          makePart('ult.glb', 0, 4, {
            sounds: [
              {
                time: 0,
                voice: {
                  languages: {
                    CN: [{ sounds: ['aaaa1111bbbb2222.m4a'] }],
                    JP: [{ sounds: ['cccc3333dddd4444.m4a'] }],
                  },
                },
              },
            ],
          }),
        ],
        loop: false,
        loopTail: false,
      },
      actor,
    );

    player.seek(0.2);
    audio.tick(player);
    await flushAsync();
    audio.tick(player);
    expect(rpcCallMock).toHaveBeenCalledWith('viewer.motionAsset', {
      kind: 'audio',
      file: 'aaaa1111bbbb2222.m4a',
    });

    audio.configure(false, 'JP', 0.8);
    audio.tick(player);
    await flushAsync();
    expect(rpcCallMock).toHaveBeenCalledWith('viewer.motionAsset', {
      kind: 'audio',
      file: 'cccc3333dddd4444.m4a',
    });

    player.dispose();
    audio.dispose();
  });
});
