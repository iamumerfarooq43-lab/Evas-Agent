import { useState } from 'react';
import Orb from './Orb.jsx';
import Chat from './Chat.jsx';
import { Icon } from './Icons.jsx';

export const STATE_NAME = { idle: 'Ready', listening: 'Listening', thinking: 'Processing', speaking: 'Speaking' };
const SUGGESTIONS = [
  'Brief me on my day',
  'Pick me up from Gulberg Lahore and drop me at Lahore Airport. How far is it?',
  'Show my sticky notes',
  'Create a folder AgentDemo on D drive, make an HTML page with a hero section and a button, run it and show me',
];
const LABELS = ['Brief me on my day', 'Route Gulberg to Airport', 'Show my sticky notes', 'Build an HTML page on D drive'];

export default function Main({ theme, mode, stateHint, live, levelRef, items, busy, input, setInput, inputRef, onSend, onMic, micMuted, onMicMute, actions }) {
  const [userExpanded, setUserExpanded] = useState(false);
  const hasChat = items.length > 0;
  const compact = hasChat && !userExpanded;
  const dot = mode === 'idle' ? 'var(--green)' : mode === 'thinking' ? 'var(--blue-hi)' : 'var(--claude)';

  const submit = e => { e.preventDefault(); if (input.trim()) { onSend(input, 'typed'); setInput(''); } };

  return (
    <main className="main">
      <section className={`stage${hasChat ? ' has-chat' : ''}${compact ? ' compact' : ''}`} aria-label="Voice">
        <Orb mode={mode} levelRef={levelRef} theme={theme} />
        <div className="stage-info">
          <div className="state" aria-live="polite">
            <span className="dot" style={{ background: dot, boxShadow: `0 0 8px ${dot}` }} />
            <span><b>{STATE_NAME[mode]}</b>{stateHint ? ` · ${stateHint}` : ''}</span>
          </div>
          <div className="live">{live}</div>
        </div>
        <button className="stage-toggle" aria-expanded={!compact} aria-label={compact ? 'Expand voice orb' : 'Collapse voice orb'}
          onClick={() => setUserExpanded(!compact ? false : true)}>
          <Icon name="up" size={16} width={2} />
        </button>
        <div className="suggest">
          {SUGGESTIONS.map((s, i) => <button key={s} className="sugg" disabled={busy} onClick={() => onSend(s, 'typed')}>{LABELS[i]}</button>)}
        </div>
      </section>

      <Chat items={items} actions={actions} />

      <div className="composer">
        <form className="composer-inner" onSubmit={submit}>
          <div className="field">
            <label htmlFor="ask" className="sr">Message</label>
            <input id="ask" ref={inputRef} autoComplete="off" value={input} onChange={e => setInput(e.target.value)}
              placeholder={busy ? 'Working on it…' : 'Type a message, or tap the mic and speak…'} />
            <button type="submit" className="icon-btn" aria-label="Send" disabled={busy}><Icon name="send" /></button>
          </div>
          <button type="button" className={`mic-mute${micMuted ? ' on' : ''}`} onClick={onMicMute} aria-pressed={micMuted}
            aria-label={micMuted ? 'Unmute microphone' : 'Mute microphone'} title={micMuted ? 'Unmute microphone' : 'Mute microphone'}>
            <Icon name={micMuted ? 'micOff' : 'mic'} size={18} width={2} />
          </button>
          <button type="button" className={`mic${mode === 'listening' ? ' on' : ''}${micMuted && mode !== 'speaking' ? ' muted' : ''}`} onClick={onMic}
            aria-label={mode === 'listening' ? 'Stop listening' : mode === 'speaking' ? 'Stop speaking' : micMuted ? 'Microphone is muted' : 'Start talking'}>
            <Icon name={mode === 'speaking' ? 'stop' : micMuted ? 'micOff' : 'mic'} size={24} width={2} />
          </button>
        </form>
      </div>
    </main>
  );
}
