import { useCallback, useMemo, useRef } from 'react';
import { tts } from '../api.js';

/** Plays replies with the backend's neural voice; falls back to the browser voice. */
export function useSpeech() {
  const audioRef = useRef(null);
  const cancelled = useRef(false);

  const stop = useCallback(() => {
    cancelled.current = true;
    if (audioRef.current) { audioRef.current.pause(); audioRef.current = null; }
    window.speechSynthesis?.cancel();
  }, []);

  // onStart fires when sound actually begins (not while the voice is still being generated).
  const speakOne = useCallback(async (text, language = 'en', onStart) => {
    if (!text || cancelled.current) return;
    let blob = null;
    try { blob = await tts(text, language); } catch { /* use fallback */ }
    if (cancelled.current) return;
    if (blob) {
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      audioRef.current = audio;
      audio.onplaying = () => onStart?.();
      await new Promise(resolve => { audio.onended = audio.onerror = resolve; audio.play().catch(resolve); });
      URL.revokeObjectURL(url);
      return;
    }
    if (!window.speechSynthesis) return;
    await new Promise(resolve => {
      const u = new SpeechSynthesisUtterance(text);
      u.lang = language;
      u.onstart = () => onStart?.();
      u.onend = u.onerror = resolve;
      window.speechSynthesis.speak(u);
    });
  }, []);

  /** parts: [{text, language}] spoken one after another. onStart() runs once, when audio first plays. */
  const speak = useCallback(async (parts, onStart) => {
    stop();
    cancelled.current = false;
    let started = false;
    const once = () => { if (!started) { started = true; onStart?.(); } };
    for (const p of parts) await speakOne(p.text, p.language, once);
  }, [speakOne, stop]);

  return useMemo(() => ({ speak, stop }), [speak, stop]);
}
