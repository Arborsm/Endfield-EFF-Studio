import { call } from '../rpc/client';
import { studioFileUrl } from '../files/studioFileUrl';
import type { MotionPlayer } from './motionProgram';

export interface AudioTrack { versions: { file: string }[]; loopStart?: number; loopEnd?: number }
interface VoiceChoice { weight?: number; sounds: string[]; volumes?: number[]; volume?: number }
export interface SoundEvent { time: number; delay?: number; voice?: { languages: Record<string, VoiceChoice[]> } }
interface Cue { partIndex: number; file: string; at: number; until: number; gain: number; speed: number; offset: number; loopStart?: number; loopEnd?: number }
interface Source { node: AudioBufferSourceNode; gain: GainNode }

function chooseVoice(choices: VoiceChoice[]) {
  let weight = Math.random() * choices.reduce((total, item) => total + (item.weight ?? 1), 0);
  return choices.find(item => (weight -= item.weight ?? 1) < 0) ?? choices[0];
}

/** Audio is scheduled against montage seconds, including offsets and cross-part tails. */
export class MotionAudio {
  private context?: AudioContext;
  private buffers = new Map<string, AudioBuffer>();
  private fetching = new Set<string>();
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
    window.addEventListener('pointerdown', this.unlock, true);
    window.addEventListener('keydown', this.unlock, true);
  }
  private unlock = () => {
    if (this.muted) {
      return;
    }
    this.context ??= new AudioContext();
    if (this.context.state === 'suspended') {
      void this.context.resume().catch(() => { });
    }
  };
  configure(muted: boolean, language: string, volume: number) {
    this.volume = volume;
    for (const [cue, source] of this.active) {
      source.gain.gain.value = cue.gain * volume;
    }
    if (this.muted === muted && this.language === language) {
      return;
    }
    this.muted = muted;
    this.language = language;
    this.stop();
    if (!muted && navigator.userActivation.hasBeenActive) {
      this.unlock();
    }
  }
  private load(file: string) {
    if (!this.context || this.buffers.has(file) || this.fetching.has(file) || this.failures.has(file)) {
      return;
    }
    const context = this.context;
    this.fetching.add(file);
    void call<{ rootId: string; relativePath: string }>('viewer.motionAsset', { kind: 'audio', file })
      .then(async ref => {
        const response = await fetch(studioFileUrl(ref.rootId, ref.relativePath));
        if (!response.ok) {
          throw Error('Audio ' + response.status);
        }
        const buffer = await context.decodeAudioData(await response.arrayBuffer());
        if (!this.disposed) {
          this.buffers.set(file, buffer);
          if (this.buffers.size > 32) {
            const oldestKey = this.buffers.keys().next().value;
            if (oldestKey !== undefined) {
              this.buffers.delete(oldestKey);
            }
          }
        }
      }).catch(() => this.failures.add(file)).finally(() => this.fetching.delete(file));
  }
  private bind(player: MotionPlayer) {
    this.stop();
    this.player = player;
    player.program.parts.forEach((part, i) => {
      const end = player.program.parts[i + 1]?.at ?? player.duration;
      const file = part.track?.versions[0]?.file;
      if (file) {
        this.cues.push({ partIndex: i, file, at: part.at, until: end, gain: 1, speed: part.speed, offset: part.offset, loopStart: part.track?.loopStart, loopEnd: part.track?.loopEnd });
      }
      for (const event of part.sounds ?? []) {
        const choices = event.voice?.languages[this.language];
        if (!choices?.length) {
          continue;
        }
        const choice = chooseVoice(choices);
        const index = Math.floor(Math.random() * choice.sounds.length);
        const start = part.at + (event.time + (event.delay ?? 0) - part.offset) / part.speed;
        if (choice.sounds[index] && start < end) {
          this.cues.push({ partIndex: i, file: choice.sounds[index], at: start, until: player.duration, gain: choice.volumes?.[index] ?? choice.volume ?? 1, speed: part.speed, offset: 0 });
        }
      }
    });
    this.cues.forEach(c => this.load(c.file));
  }
  private silence(cue: Cue) {
    const source = this.active.get(cue);
    if (!source) {
      return;
    }
    source.node.stop();
    source.node.disconnect();
    source.gain.disconnect();
    this.active.delete(cue);
  }
  tick(player: MotionPlayer) {
    if (this.muted || this.disposed || this.context?.state !== 'running') {
      return;
    }
    if (this.player !== player) {
      this.bind(player);
    }
    const context = this.context, t = player.time, clock = context.currentTime;
    const jumped = t < this.previousTime || Math.abs(t - this.previousTime - (clock - this.previousClock) * this.previousSpeed) > 0.08;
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
      const node = context.createBufferSource(), gain = context.createGain();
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
  stop() {
    for (const cue of this.active.keys()) {
      this.silence(cue);
    }
    this.player = undefined;
    this.cues = [];
    this.previousTime = -1;
    this.failures.clear();
  }
  dispose() {
    this.disposed = true;
    this.stop();
    this.buffers.clear();
    window.removeEventListener('pointerdown', this.unlock, true);
    window.removeEventListener('keydown', this.unlock, true);
    if (this.context) {
      void this.context.close();
    }
  }
}
