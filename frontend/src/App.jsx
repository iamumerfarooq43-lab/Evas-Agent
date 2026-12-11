import { useCallback, useEffect, useRef, useState } from 'react';
import { api, chat, connectSocket, resetChat, store, transcribe } from './api.js';
import { useLayout, SIZES } from './hooks/useLayout.js';
import { useMic } from './hooks/useMic.js';
import { useSpeech } from './hooks/useSpeech.js';
import { Icon, PanelIcon } from './components/Icons.jsx';
import Sash from './components/Sash.jsx';
import Sidebar, { VIEWS, TITLES } from './components/Sidebar.jsx';
import Main, { STATE_NAME } from './components/Main.jsx';
import RightPanel from './components/RightPanel.jsx';
import CommandPalette from './components/CommandPalette.jsx';
import { codeFilePath } from './components/Cards.jsx';
import { THEMES, applyTheme, nextTheme, themeLabel } from './themes.js';

const now = () => new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
const READY_HINT = 'tap the mic or type below';
let nextId = 1;
const newId = () => nextId++;

export default function App() {
  const { layout, update, toggleLeft, toggleRight, openView, showView } = useLayout();
  const [status, setStatus] = useState(null);
  const [online, setOnline] = useState(false);
  const [items, setItems] = useState([]);
  const [mode, setMode] = useState('idle');
  const [hint, setHint] = useState(READY_HINT);
  const [live, setLive] = useState('');
  const [busy, setBusy] = useState(false);
  const [input, setInput] = useState('');
  const [log, setLog] = useState([]);
  const [refreshKey, setRefreshKey] = useState(0);
  const [prefs, setPrefs] = useState(() => store.get('prefs', { speak: true, autoSend: true }));
  const [chats, setChats] = useState(() => store.get('chats', []));
  const [activeChat, setActiveChat] = useState(null);
  const [routes, setRoutes] = useState(() => store.get('routes', []));
  const [projects, setProjects] = useState(() => store.get('projects', []));
  const [toastMsg, setToastMsg] = useState('');
  const [palette, setPalette] = useState(false);
  const [clock, setClock] = useState(now());

  const levelRef = useRef(0);
  const inputRef = useRef(null);
  const busyRef = useRef(false);
  const prefsRef = useRef(prefs);
  const modeRef = useRef(mode);
  modeRef.current = mode;
  const toolEventsRef = useRef(0);
  const activeChatRef = useRef(null);
  prefsRef.current = prefs;
  activeChatRef.current = activeChat;
  const speech = useSpeech();

  // ── small helpers ──
  const toastTimer = useRef();
  const toast = useCallback(msg => {
    setToastMsg(msg);
    clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToastMsg(''), 2000);
  }, []);
  const push = useCallback(item => setItems(list => [...list, { id: newId(), time: now(), ...item }]), []);
  const addLog = useCallback((text, cls = 't') => setLog(l => [...l.slice(-60), { id: newId(), time: now(), text, cls }]), []);
  const prefill = useCallback(text => { setInput(text); setTimeout(() => inputRef.current?.focus(), 0); }, []);
  const setBusyBoth = v => { busyRef.current = v; setBusy(v); };

  // ── persistence ──
  useEffect(() => store.set('prefs', prefs), [prefs]);
  const theme = THEMES.some(t => t.id === prefs.theme) ? prefs.theme : 'dark';
  useEffect(() => { applyTheme(theme); }, [theme]);
  const setTheme = useCallback(id => setPrefs(p => ({ ...p, theme: id })), []);
  useEffect(() => store.set('chats', chats.slice(0, 30)), [chats]);
  useEffect(() => store.set('routes', routes), [routes]);
  useEffect(() => store.set('projects', projects), [projects]);
  useEffect(() => {
    if (!activeChat) return;
    const saved = items.slice(-150).map(({ fresh, ...rest }) => (rest.tool ? { ...rest, tool: { ...rest.tool, output: rest.tool.output.slice(0, 4000) } } : rest));
    setChats(cs => cs.map(c => (c.id === activeChat ? { ...c, items: saved, updated: Date.now() } : c)));
  }, [items, activeChat]);

  // ── backend status + live events ──
  useEffect(() => { api('/api/status').then(setStatus).catch(() => setStatus(null)); }, [online]);
  useEffect(() => connectSocket(msg => {
    if (msg.type === 'thinking' && busyRef.current) { setMode('thinking'); setHint('thinking'); }
    if (msg.type === 'tool_start') {
      toolEventsRef.current++;
      push({ kind: 'tool', name: msg.name, args: msg.args, status: 'running' });
      setHint(`using ${msg.name.replace(/_/g, ' ')}`);
      addLog(`${msg.name} · ${msg.args?.action || 'start'}`);
    }
    if (msg.type === 'tool_end') {
      setItems(list => {
        const i = list.map(x => x.kind === 'tool' && x.status === 'running' && x.name === msg.name).lastIndexOf(true);
        if (i < 0) return list;
        const copy = list.slice(); copy[i] = { ...copy[i], status: 'done' }; return copy;
      });
    }
    if (msg.type === 'notification') {
      push({ kind: 'notification', text: msg.text });
      addLog('notification', 'w');
      setRefreshKey(k => k + 1);
      if (prefsRef.current.speak && !busyRef.current && modeRef.current === 'idle') {
        speech.speak([{ text: msg.text, language: 'en' }], () => { if (!busyRef.current) { setMode('speaking'); setHint('tap ■ to stop'); } })
          .then(() => { if (!busyRef.current && modeRef.current === 'speaking') { setMode('idle'); setHint(READY_HINT); } });
      }
    }
  }, setOnline), [push, addLog, speech]);

  useEffect(() => { const id = setInterval(() => setClock(now()), 20000); return () => clearInterval(id); }, []);

  // ── talking to the agent ──
  // `request` lets a panel call a direct endpoint (e.g. Jobs search) but show it like a chat turn.
  const send = useCallback(async (raw, via = 'typed', fromConfirm = false, request = null) => {
    const text = (raw || '').trim();
    if (!text) return;
    if (busyRef.current) { toast('Still working on the last request…'); return; }
    speech.stop();
    setBusyBoth(true);
    if (!fromConfirm) setItems(l => l.map(i => (i.kind === 'confirm' && i.state === 'open' ? { ...i, state: 'expired' } : i)));
    if (!activeChatRef.current) {
      const id = Date.now();
      setChats(cs => [{ id, title: text.slice(0, 48), updated: id, items: [] }, ...cs]);
      setActiveChat(id);
    }
    push({ kind: 'user', text, via });
    setMode('thinking'); setHint('working on it'); setLive('');
    toolEventsRef.current = 0;
    try {
      const res = await (request ? request() : chat(text));
      setItems(l => l.map(i => (i.kind === 'tool' && i.status === 'running' ? { ...i, status: 'done' } : i)));
      if (!toolEventsRef.current) res.tools.forEach(t => push({ kind: 'tool', name: t.name, args: t.args, status: 'done' }));
      push({ kind: 'agent', text: res.answer, fresh: true });
      for (const t of res.tools) {
        push({ kind: 'card', tool: t });
        addLog(`${t.name} · done`, 'g');
        if (t.name === 'maps' && t.args?.destination) {
          setRoutes(r => [{ from: t.args.origin || '', to: t.args.destination, summary: t.output.split(':').pop().trim().slice(0, 40) }, ...r].slice(0, 6));
        }
        if (t.name === 'code') {
          const p = codeFilePath(t.args || {}, t.output || '');
          if (p && /Saved /.test(t.output)) setProjects(ps => [p, ...ps.filter(x => x !== p)].slice(0, 8));
        }
      }
      if (res.pending) { push({ kind: 'confirm', prompt: res.pending_prompt || 'Please confirm.', state: 'open' }); addLog('waiting for your OK', 'w'); }
      setRefreshKey(k => k + 1);
      if (prefsRef.current.speak) {
        // Stay on "Processing" while the voice is generated; switch to "Speaking" only once audio plays.
        setHint('preparing voice');
        await speech.speak([{ text: res.speech || res.answer, language: 'en' }, ...(res.speech_extra || [])],
          () => { setMode('speaking'); setHint('tap ■ to stop'); });
      }
    } catch (e) {
      push({ kind: 'error', text: `I couldn't reach the agent (${e.message}). Is the backend running? Start it with: cd backend → python server.py` });
      addLog('backend error', 'w');
    } finally {
      setMode('idle'); setHint(READY_HINT); setBusyBoth(false);
    }
  }, [push, addLog, toast, speech]);

  const runRequest = useCallback((label, request) => send(label, 'typed', false, request), [send]);

  const answerConfirm = useCallback((id, answer) => {
    setItems(l => l.map(i => (i.id === id ? { ...i, state: answer } : i)));
    send(answer === 'yes' ? 'yes' : 'cancel', 'typed', true);
  }, [send]);

  // ── microphone ──
  const mic = useMic(levelRef, async wav => {
    if (!wav) { setMode('idle'); setHint(READY_HINT); toast("I didn't hear anything."); return; }
    setMode('thinking'); setHint('understanding your voice');
    try {
      const text = await transcribe(wav);
      if (!text) { setMode('idle'); setHint(READY_HINT); toast("Sorry, I couldn't understand that."); return; }
      setLive(`“${text}”`);
      if (prefsRef.current.autoSend) send(text, 'voice');
      else { setMode('idle'); setHint(READY_HINT); prefill(text); }
    } catch {
      setMode('idle'); setHint(READY_HINT); toast('Speech recognition failed. Is the backend running?');
    }
  });

  const onMic = async () => {
    if (mode === 'speaking') { speech.stop(); return; }
    if (mic.listening) { mic.stop(); return; }
    if (prefsRef.current.micMuted) { toast('Microphone is muted. Unmute it to talk.'); return; }
    if (busyRef.current) { toast('Still working…'); return; }
    try {
      await mic.start();
      setMode('listening'); setHint('speak now · I stop when you pause'); setLive('');
    } catch {
      toast('Microphone is blocked. Allow it in the browser address bar.');
    }
  };

  const toggleMicMute = useCallback(() => {
    const muting = !prefsRef.current.micMuted;
    setPrefs(p => ({ ...p, micMuted: muting }));
    if (muting && mic.listening) { mic.cancel(); setMode('idle'); setHint(READY_HINT); setLive(''); }
    toast(muting ? 'Microphone muted' : 'Microphone on');
  }, [mic, toast]);

  // ── chats ──
  const newChat = useCallback(async () => {
    speech.stop();
    try { await resetChat(); } catch { /* backend offline */ }
    setItems([]); setActiveChat(null); addLog('new chat', 'g');
  }, [addLog, speech]);
  const openChat = id => {
    const c = chats.find(x => x.id === id);
    if (!c) return;
    setItems(c.items.map(i => ({ ...i, fresh: false, ...(i.kind === 'confirm' && i.state === 'open' ? { state: 'expired' } : {}) })));
    setActiveChat(id);
  };

  // ── keyboard shortcuts ──
  useEffect(() => {
    const onKey = e => {
      const k = e.key.toLowerCase();
      if ((e.ctrlKey || e.metaKey) && k === 'k') { e.preventDefault(); setPalette(true); }
      else if ((e.ctrlKey || e.metaKey) && e.altKey && k === 'b') { e.preventDefault(); toggleRight(); }
      else if ((e.ctrlKey || e.metaKey) && k === 'b') { e.preventDefault(); toggleLeft(); }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [toggleLeft, toggleRight]);

  const commands = [
    { label: 'Start talking', hint: 'mic', run: onMic },
    { label: 'Brief me on my day', hint: 'briefing', run: () => send('Brief me on my day') },
    { label: 'Show my unread emails', hint: 'gmail', run: () => send('Show my unread emails') },
    { label: "What's on my calendar today?", hint: 'calendar', run: () => send("What's on my calendar today?") },
    { label: 'Show my sticky notes', hint: 'sticky_notes', run: () => send('Show my sticky notes') },
    { label: 'New chat', hint: 'chat', run: newChat },
    { label: 'Toggle left panel', hint: 'Ctrl+B', run: () => toggleLeft() },
    { label: 'Toggle right panel', hint: 'Ctrl+Alt+B', run: () => toggleRight() },
    { label: 'Reset panel sizes', hint: 'view', run: () => update({ lw: SIZES.lw, rw: SIZES.rw }) },
    { label: prefs.micMuted ? 'Unmute microphone' : 'Mute microphone', hint: 'mic', run: toggleMicMute },
    { label: prefs.speak ? 'Mute spoken replies' : 'Speak replies aloud', hint: 'voice', run: () => setPrefs(p => ({ ...p, speak: !p.speak })) },
    ...THEMES.map(t => ({ label: `Theme: ${t.label}${t.id === theme ? ' (current)' : ''}`, hint: 'theme', run: () => setTheme(t.id) })),
    ...VIEWS.map(([v, t]) => ({ label: `Go to ${t}`, hint: 'panel', run: () => showView(v) })),
  ];
  commands.ask = text => send(text);

  const actions = { send, prefill, toast, answerConfirm };
  const name = status?.assistant_name || 'Assistant';
  const { lw, rw, lOpen, rOpen, view } = layout;

  return (
    <>
      <div className="app">
        <header>
          <div className="brand"><span className="brand-dot" aria-hidden="true" />{name} <small className="hide-sm">· voice agent</small></div>
          <button className="search" aria-label="Open command palette" onClick={() => setPalette(true)}>
            <Icon name="search" size={14} width={2} /><span>Ask {name} or run a command…</span><kbd>Ctrl K</kbd>
          </button>
          <span className={`chip state-chip ${mode}`} aria-live="polite" title={STATE_NAME[mode]}>
            <span className="dot" />{STATE_NAME[mode]}{prefs.micMuted && <Icon name="micOff" size={13} width={2} />}
          </span>
          <span className={`chip hide-sm${online ? '' : ' offline'}`}><span className="dot" />{online ? `Online · ${status?.model || 'agent'}` : 'Backend offline'}</span>
          <div className="layout-btns">
            <button className="lbtn" aria-label={`Theme: ${themeLabel(theme)}. Switch to ${themeLabel(nextTheme(theme))}`}
              title={`Theme: ${themeLabel(theme)} (click for ${themeLabel(nextTheme(theme))})`} onClick={() => setTheme(nextTheme(theme))}>
              <Icon name="palette" size={18} width={1.7} />
            </button>
            <button className="lbtn" aria-label="Toggle left panel (Ctrl+B)" title="Toggle left panel (Ctrl+B)" aria-pressed={lOpen} onClick={() => toggleLeft()}><PanelIcon side="left" /></button>
            <button className="lbtn" aria-label="Toggle right panel (Ctrl+Alt+B)" title="Toggle right panel (Ctrl+Alt+B)" aria-pressed={rOpen} onClick={() => toggleRight()}><PanelIcon side="right" /></button>
          </div>
        </header>

        <div className={`body${lOpen ? '' : ' l-closed'}${rOpen ? '' : ' r-closed'}`} style={{ '--lw': `${lw}px`, '--rw': `${rw}px` }}>
          <nav className="activity" aria-label="Sections">
            {VIEWS.map(([v, title, icon]) => (
              <span key={v} style={{ display: 'contents' }}>
                {v === 'settings' && <span className="act-spacer" />}
                <button className={`act${lOpen && view === v ? ' on' : ''}`} aria-label={title} title={title} onClick={() => openView(v)}>
                  <Icon name={icon} size={22} width={1.7} />
                </button>
              </span>
            ))}
          </nav>

          {lOpen && (
            <Sidebar view={view} onClose={() => toggleLeft(false)} onNewChat={newChat} send={send} prefill={prefill} busy={busy}
              refreshKey={refreshKey} chats={chats} activeChat={activeChat} onOpenChat={openChat} routes={routes} projects={projects}
              status={status} prefs={prefs} setPrefs={setPrefs} toast={toast} runRequest={runRequest} theme={theme} setTheme={setTheme} />
          )}
          {lOpen && <Sash id="resizeL" label="Resize left panel" width={lw} dir={1} min={SIZES.lMin} max={SIZES.lMax} def={SIZES.lw}
            onResize={w => update({ lw: w })} onClose={() => toggleLeft(false)} onToast={toast} />}

          <Main theme={theme} mode={mode} stateHint={hint} live={live} levelRef={levelRef} items={items} busy={busy}
            input={input} setInput={setInput} inputRef={inputRef} onSend={send} onMic={onMic} micMuted={!!prefs.micMuted} onMicMute={toggleMicMute} actions={actions} />

          {rOpen && <Sash id="resizeR" label="Resize right panel" width={rw} dir={-1} min={SIZES.rMin} max={SIZES.rMax} def={SIZES.rw}
            onResize={w => update({ rw: w })} onClose={() => toggleRight(false)} onToast={toast} />}
          {rOpen && <RightPanel onClose={() => toggleRight(false)} refreshKey={refreshKey} log={log} send={send} busy={busy} />}
        </div>

        <footer className="status">
          <span className="remote">● {name}</span>
          <span>{mode === 'idle' ? 'Idle' : STATE_NAME[mode]}</span>
          <span className="hide-sm">{status?.stt || ''}</span>
          <span className="grow" />
          <span className="hide-sm">{TITLES[view]}</span>
          <span>{clock}</span>
        </footer>
      </div>

      <CommandPalette open={palette} onClose={() => setPalette(false)} commands={commands} />
      <div className={`toast${toastMsg ? ' show' : ''}`} role="status">{toastMsg}</div>
    </>
  );
}
