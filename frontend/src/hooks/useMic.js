import { useCallback, useRef, useState } from 'react';

const TARGET_RATE = 16000;     // what Whisper wants
const SILENCE_MS = 1500;       // stop after this much quiet once you've spoken
const MAX_MS = 20000;
const SPEECH_RMS = 0.02;

function downsample(samples, inRate) {
  if (inRate === TARGET_RATE) return samples;
  const ratio = inRate / TARGET_RATE;
  const out = new Float32Array(Math.floor(samples.length / ratio));
  for (let i = 0; i < out.length; i++) {
    const start = Math.floor(i * ratio), end = Math.min(samples.length, Math.floor((i + 1) * ratio));
    let sum = 0;
    for (let j = start; j < end; j++) sum += samples[j];
    out[i] = sum / Math.max(1, end - start);
  }
  return out;
}

function encodeWav(samples, rate) {
  const buffer = new ArrayBuffer(44 + samples.length * 2);
  const v = new DataView(buffer);
  const text = (o, s) => [...s].forEach((c, i) => v.setUint8(o + i, c.charCodeAt(0)));
  text(0, 'RIFF'); v.setUint32(4, 36 + samples.length * 2, true); text(8, 'WAVE');
  text(12, 'fmt '); v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true);
  v.setUint32(24, rate, true); v.setUint32(28, rate * 2, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true);
  text(36, 'data'); v.setUint32(40, samples.length * 2, true);
  for (let i = 0; i < samples.length; i++) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    v.setInt16(44 + i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Blob([buffer], { type: 'audio/wav' });
}

/**
 * Records from the microphone, feeds the live level to the orb (levelRef),
 * stops by itself after a pause, and calls onDone(wavBlob | null).
 */
export function useMic(levelRef, onDone) {
  const [listening, setListening] = useState(false);
  const rec = useRef(null);
  const doneRef = useRef(onDone);
  doneRef.current = onDone;

  // discard=true drops the recording without calling onDone (used when the mic is muted mid-recording).
  const stop = useCallback((discard = false) => {
    const r = rec.current;
    if (!r) return;
    rec.current = null;
    r.proc.disconnect(); r.src.disconnect();
    r.stream.getTracks().forEach(t => t.stop());
    r.ctx.close();
    setListening(false);
    levelRef.current = 0;
    if (discard === true) return;
    if (!r.heard) { doneRef.current(null); return; }
    const all = new Float32Array(r.chunks.reduce((n, c) => n + c.length, 0));
    let o = 0;
    for (const c of r.chunks) { all.set(c, o); o += c.length; }
    doneRef.current(encodeWav(downsample(all, r.ctx.sampleRate), TARGET_RATE));
  }, [levelRef]);

  const start = useCallback(async () => {
    if (rec.current) return;
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    const src = ctx.createMediaStreamSource(stream);
    const proc = ctx.createScriptProcessor(4096, 1, 1);
    const r = { stream, ctx, src, proc, chunks: [], heard: false, started: performance.now(), lastLoud: performance.now() };
    proc.onaudioprocess = e => {
      const data = e.inputBuffer.getChannelData(0);
      r.chunks.push(new Float32Array(data));
      let sum = 0;
      for (let i = 0; i < data.length; i++) sum += data[i] * data[i];
      const rms = Math.sqrt(sum / data.length);
      levelRef.current = Math.min(1, rms * 9);
      const now = performance.now();
      if (rms > SPEECH_RMS) { r.heard = true; r.lastLoud = now; }
      if ((r.heard && now - r.lastLoud > SILENCE_MS) || now - r.started > MAX_MS) setTimeout(stop, 0);
    };
    src.connect(proc);
    proc.connect(ctx.destination);   // needed for processing; we never write output, so it stays silent
    rec.current = r;
    setListening(true);
  }, [levelRef, stop]);

  const cancel = useCallback(() => stop(true), [stop]);

  return { listening, start, stop, cancel };
}
