// Small helpers for talking to the Python backend (backend/server.py).

export async function api(path, { method = 'GET', body } = {}) {
  const res = await fetch(path, {
    method,
    headers: body !== undefined ? { 'Content-Type': 'application/json' } : undefined,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try { detail = (await res.json()).detail || detail; } catch { /* not JSON */ }
    throw new Error(detail);
  }
  return res.json();
}

export const chat = text => api('/api/chat', { method: 'POST', body: { text } });
export const resetChat = () => api('/api/reset', { method: 'POST', body: {} });

export async function transcribe(wavBlob) {
  const res = await fetch('/api/transcribe', { method: 'POST', headers: { 'Content-Type': 'audio/wav' }, body: wavBlob });
  if (!res.ok) throw new Error('Speech recognition failed');
  return (await res.json()).text || '';
}

/** Returns an MP3 Blob, or null when the backend can't speak. */
export async function tts(text, language = 'en') {
  const res = await fetch('/api/tts', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text, language }) });
  if (res.status !== 200) return null;
  return res.blob();
}

// ── Resume (Jobs panel) ──
export const getCv = () => api('/api/cv');
export const deleteCv = () => api('/api/cv', { method: 'DELETE' });
export async function uploadCv(file, signal) {
  const res = await fetch('/api/cv', {
    method: 'POST', signal, body: file,
    headers: { 'Content-Type': file.type || 'application/octet-stream', 'X-Filename': encodeURIComponent(file.name) },
  });
  if (!res.ok) {
    let detail = 'Upload failed';
    try { detail = (await res.json()).detail || detail; } catch { /* not JSON */ }
    throw new Error(detail);
  }
  return (await res.json()).profile;
}

/** Live events. Reconnects automatically; returns a function that closes it. */
export function connectSocket(onMessage, onStatus) {
  let ws, timer, ping, closed = false;
  const open = () => {
    ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws`);
    ws.onopen = () => { onStatus(true); ping = setInterval(() => ws.readyState === 1 && ws.send('ping'), 25000); };
    ws.onmessage = e => { try { onMessage(JSON.parse(e.data)); } catch { /* ignore */ } };
    ws.onclose = () => { onStatus(false); clearInterval(ping); if (!closed) timer = setTimeout(open, 2000); };
  };
  open();
  return () => { closed = true; clearTimeout(timer); clearInterval(ping); ws?.close(); };
}

export const store = {
  get(key, fallback) { try { const v = localStorage.getItem('agent.' + key); return v === null ? fallback : JSON.parse(v); } catch { return fallback; } },
  set(key, value) { try { localStorage.setItem('agent.' + key, JSON.stringify(value)); } catch { /* private mode */ } },
};
