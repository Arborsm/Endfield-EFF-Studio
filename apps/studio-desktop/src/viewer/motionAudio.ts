import { studioFileUrl } from '../files/studioFileUrl';
import { call } from '../rpc/client';
import type { MotionPlayer } from './motionProgram';

export interface AudioTrack {
  versions: { file: string }[];
  loopStart?: number;
  loopEnd?: number;
}

interface VoiceChoice {
  weight?: number;
  sounds: string[];
  volumes?: number[];
  volume?: number;
}

export interface SoundEvent {
  time: number;
  delay?: number;
  voice?: { languages: Record<string, VoiceChoice[]> };
}

interface Cue {
  partIndex: number;
  file: string;
  at: number;
  until: number;
  gain: number;
  speed: number;
  offset: number;
  loopStart?: number;
  loopEnd?: number;
}

interface Source {
  node: AudioBufferSourceNode;
  gain: GainNode;
}

const MAX_CACHED_BUFFERS = 32;
const UNLOCK_EVENTS = ['pointerdown', 'pointerup', 'click', 'keydown'] as const;

function chooseVoice(choices: VoiceChoice[]): VoiceChoice {
  let weight = Math.random() * choices.reduce((total, item) => total + (item.weight ?? 1), 0);
  return choices.find((item) => (weight -= item.weight ?? 1) < 0) ?? choices[0];
}

function setBoundedMap<K, V>(map: Map<K, V>, key: K, value: V, limit: number): void {
  map.set(key, value);
  if (map.size > limit) {
    const oldestKey = map.keys().next().value;
    if (oldestKey !== undefined) {
      map.delete(oldestKey);
    }
  }
}

/** Audio is scheduled against montage seconds, including offsets and cross-part tails. */
export class MotionAudio {
  private context?: AudioContext;
  private buffers = new Map<string, AudioBuffer>();
  private rawBuffers = new Map<string, ArrayBuffer>();
  private fetching = new Set<string>();
  private decoding = new Set<string>();
  private failures = new Set<string>();
  private active = new Map<Cue, Source>();
  private player?: MotionPlayer;
  private cues: Cue[] = [];
  private previousTime = -1;
  private previousClock = -1;
  private previousSpeed = 1;
  private volume = 0.8;
  private muted = false;
  private language = 'CN';
  private disposed = false;

  constructor() {
    if (typeof window !== 'undefined') {
      for (const eventName of UNLOCK_EVENTS) {
        window.addEventListener(eventName, this.unlock, true);
      }
    }
    if (this.canAutoUnlock()) {
      this.unlock();
    }
  }

  private canAutoUnlock(): boolean {
    if (typeof navigator === 'undefined') {
      return false;
    }
    if ('userActivation' in navigator && navigator.userActivation) {
      return navigator.userActivation.hasBeenActive;
    }
    return true;
  }

  private unlock = () => {
    if (this.muted || this.disposed || typeof AudioContext === 'undefined') {
      return;
    }
    this.context ??= new AudioContext();
    if (this.context.state === 'suspended') {
      void this.context.resume().catch(() => {});
    }
    this.decodePendingRawBuffers();
  };

  configure(muted: boolean, language: string, volume: number): void {
    this.volume = volume;
    for (const [cue, source] of this.active) {
      source.gain.gain.value = cue.gain * volume;
    }
    if (this.muted === muted && this.language === language) {
      if (
        !muted &&
        (!this.context || this.context.state === 'suspended') &&
        this.canAutoUnlock()
      ) {
        this.unlock();
      }
      return;
    }
    this.muted = muted;
    this.language = language;
    this.stop();
    if (!muted && this.canAutoUnlock()) {
      this.unlock();
    }
  }

  private decodeBuffer(file: string, rawBytes: ArrayBuffer): void {
    const context = this.context;
    if (
      !context ||
      this.disposed ||
      this.buffers.has(file) ||
      this.decoding.has(file)
    ) {
      return;
    }
    this.decoding.add(file);
    void context
      .decodeAudioData(rawBytes)
      .then((buffer) => {
        if (!this.disposed) {
          setBoundedMap(this.buffers, file, buffer, MAX_CACHED_BUFFERS);
        }
      })
      .catch(() => {
        this.failures.add(file);
      })
      .finally(() => {
        this.decoding.delete(file);
      });
  }

  private decodePendingRawBuffers(): void {
    if (!this.context || this.disposed || !this.rawBuffers.size) {
      return;
    }
    const pendingEntries = Array.from(this.rawBuffers.entries());
    this.rawBuffers.clear();
    for (const [file, bytes] of pendingEntries) {
      this.decodeBuffer(file, bytes);
    }
  }

  private load(file: string): void {
    if (
      this.disposed ||
      this.buffers.has(file) ||
      this.rawBuffers.has(file) ||
      this.fetching.has(file) ||
      this.decoding.has(file) ||
      this.failures.has(file)
    ) {
      return;
    }
    this.fetching.add(file);
    void call<{ rootId: string; relativePath: string }>('viewer.motionAsset', {
      kind: 'audio',
      file,
    })
      .then(async (ref) => {
        const response = await fetch(studioFileUrl(ref.rootId, ref.relativePath));
        if (!response.ok) {
          throw new Error(`Audio ${response.status}`);
        }
        const rawBytes = await response.arrayBuffer();
        if (this.disposed) {
          return;
        }
        if (this.context) {
          this.decodeBuffer(file, rawBytes);
        } else {
          setBoundedMap(this.rawBuffers, file, rawBytes, MAX_CACHED_BUFFERS);
        }
      })
      .catch(() => {
        this.failures.add(file);
      })
      .finally(() => {
        this.fetching.delete(file);
      });
  }

  private bind(player: MotionPlayer): void {
    this.stop();
    this.player = player;
    player.program.parts.forEach((part, index) => {
      const end = player.program.parts[index + 1]?.at ?? player.duration;
      const file = part.track?.versions[0]?.file;
      if (file) {
        this.cues.push({
          partIndex: index,
          file,
          at: part.at,
          until: end,
          gain: 1,
          speed: part.speed,
          offset: part.offset,
          loopStart: part.track?.loopStart,
          loopEnd: part.track?.loopEnd,
        });
      }
      for (const event of part.sounds ?? []) {
        const choices = event.voice?.languages[this.language];
        if (!choices?.length) {
          continue;
        }
        const choice = chooseVoice(choices);
        const choiceIndex = Math.floor(Math.random() * choice.sounds.length);
        const start = part.at + (event.time + (event.delay ?? 0) - part.offset) / part.speed;
        const soundFile = choice.sounds[choiceIndex];
        if (soundFile && start < end) {
          this.cues.push({
            partIndex: index,
            file: soundFile,
            at: start,
            until: player.duration,
            gain: choice.volumes?.[choiceIndex] ?? choice.volume ?? 1,
            speed: part.speed,
            offset: 0,
          });
        }
      }
    });
    for (const cue of this.cues) {
      this.load(cue.file);
    }
  }

  private silence(cue: Cue): void {
    const source = this.active.get(cue);
    if (!source) {
      return;
    }
    source.node.stop();
    source.node.disconnect();
    source.gain.disconnect();
    this.active.delete(cue);
  }

  tick(player: MotionPlayer): void {
    if (this.muted || this.disposed) {
      return;
    }
    if (this.player !== player) {
      this.bind(player);
    }
    if (!this.context && this.canAutoUnlock()) {
      this.unlock();
    }
    if (this.context?.state !== 'running') {
      return;
    }
    this.decodePendingRawBuffers();

    const context = this.context;
    const t = player.time;
    const clock = context.currentTime;
    const driftLimit = Math.max(0.12, 0.08 * this.previousSpeed);
    const jumped =
      t < this.previousTime ||
      Math.abs(t - this.previousTime - (clock - this.previousClock) * this.previousSpeed) >
        driftLimit;
    if (jumped || player.paused || player.speed !== this.previousSpeed) {
      for (const cue of this.active.keys()) {
        this.silence(cue);
      }
    }
    this.previousTime = t;
    this.previousClock = clock;
    this.previousSpeed = player.speed;
    if (player.paused) {
      return;
    }

    for (const cue of this.cues) {
      if (player.inRepeatedTail && cue.partIndex !== player.partIndex) {
        this.silence(cue);
        continue;
      }
      const buffer = this.buffers.get(cue.file);
      let offset = (t - cue.at) * cue.speed + cue.offset;
      const loopStart = cue.loopStart ?? 0;
      const loopEnd = cue.loopEnd;
      const looping =
        loopEnd != null &&
        loopEnd > loopStart &&
        loopEnd <= (buffer?.duration ?? 0) + 0.05;
      if (looping && loopEnd != null && offset >= loopEnd) {
        offset = loopStart + ((offset - loopEnd) % (loopEnd - loopStart));
      }
      if (!buffer || t < cue.at || t >= cue.until || offset < 0 || offset >= buffer.duration) {
        this.silence(cue);
        continue;
      }
      if (this.active.has(cue)) {
        continue;
      }
      const node = context.createBufferSource();
      const gain = context.createGain();
      node.buffer = buffer;
      node.playbackRate.value = player.speed * cue.speed;
      node.loop = looping;
      node.loopStart = cue.loopStart ?? 0;
      node.loopEnd = cue.loopEnd ?? 0;
      gain.gain.value = cue.gain * this.volume;
      node.connect(gain);
      gain.connect(context.destination);
      this.active.set(cue, { node, gain });
      node.start(0, offset);
    }
  }

  stop(): void {
    for (const cue of this.active.keys()) {
      this.silence(cue);
    }
    this.player = undefined;
    this.cues = [];
    this.previousTime = -1;
    this.failures.clear();
  }

  dispose(): void {
    this.disposed = true;
    this.stop();
    this.buffers.clear();
    this.rawBuffers.clear();
    if (typeof window !== 'undefined') {
      for (const eventName of UNLOCK_EVENTS) {
        window.removeEventListener(eventName, this.unlock, true);
      }
    }
    if (this.context) {
      void this.context.close();
    }
  }
}
