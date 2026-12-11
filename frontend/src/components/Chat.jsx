import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Icon } from './Icons.jsx';
import { ConfirmCard, ToolCard } from './Cards.jsx';

function Typed({ text, animate }) {
  const [shown, setShown] = useState(animate ? '' : text);
  useEffect(() => {
    if (!animate) { setShown(text); return; }
    let i = 0;
    const step = Math.max(1, Math.ceil(text.length / 160));
    const id = setInterval(() => { i += step; setShown(text.slice(0, i)); if (i >= text.length) clearInterval(id); }, 14);
    return () => clearInterval(id);
  }, [text, animate]);
  return <span style={{ whiteSpace: 'pre-wrap' }}>{shown}</span>;
}

function toolSummary(args = {}) {
  const parts = [args.action, args.destination && `${args.origin || 'here'} → ${args.destination}`, args.path || args.filename || args.query || args.text || args.task]
    .filter(Boolean).map(String);
  return parts.join(' · ').slice(0, 90);
}

function Item({ item, isLast, actions }) {
  switch (item.kind) {
    case 'user':
      return <div className="msg user"><div className="bubble">{item.text}<div className="meta">{item.via === 'voice' ? 'spoken' : 'typed'} · {item.time}</div></div></div>;
    case 'agent':
      return <div className="msg agent"><span className="avatar" aria-hidden="true" /><div className="bubble"><Typed text={item.text} animate={isLast && item.fresh} /></div></div>;
    case 'error':
      return <div className="msg agent error"><span className="avatar" aria-hidden="true" /><div className="bubble">{item.text}</div></div>;
    case 'tool':
      return (
        <div className={`tool-run${item.status === 'done' ? ' done' : ''}`}>
          <span className="spin" /><span className="ok">✓</span><span className="name">{item.name}</span><span>{toolSummary(item.args)}</span>
        </div>
      );
    case 'card':
      return <ToolCard tool={item.tool} onSend={actions.send} onPrefill={actions.prefill} onToast={actions.toast} />;
    case 'confirm':
      return <ConfirmCard prompt={item.prompt} state={item.state} onAnswer={answer => actions.answerConfirm(item.id, answer)} />;
    case 'notification':
      return <div className="notice" role="status"><Icon name="bell" size={16} /><span>{item.text}</span></div>;
    default:
      return null;
  }
}

/** Scrollable conversation with a "scroll to latest" button. */
export default function Chat({ items, actions }) {
  const box = useRef(null);
  const [away, setAway] = useState(false);
  const [unseen, setUnseen] = useState(0);
  const prevCount = useRef(items.length);

  const nearBottom = () => { const el = box.current; return !el || el.scrollHeight - el.scrollTop - el.clientHeight < 90; };

  useLayoutEffect(() => {
    const added = items.length - prevCount.current;
    prevCount.current = items.length;
    if (added <= 0) return;
    if (!away) requestAnimationFrame(() => box.current?.scrollTo({ top: box.current.scrollHeight, behavior: 'smooth' }));
    else setUnseen(n => n + added);
  }, [items.length, away]);

  // Keep following while the reply is typing / cards load.
  useEffect(() => {
    const el = box.current;
    const ro = new ResizeObserver(() => { if (!away) el.scrollTop = el.scrollHeight; });
    if (el.firstElementChild) ro.observe(el.firstElementChild);
    return () => ro.disconnect();
  }, [away]);

  const onScroll = () => { const a = !nearBottom(); setAway(a); if (!a) setUnseen(0); };

  return (
    <div className="feed-wrap">
      <div className="feed" ref={box} onScroll={onScroll}>
        <div className="feed-inner">
          {items.length === 0 && <div className="empty">Your conversation appears here. Tap the mic, type below, or open a section on the left.</div>}
          {items.map((item, i) => <Item key={item.id} item={item} isLast={i === items.length - 1} actions={actions} />)}
        </div>
      </div>
      <button className={`to-bottom${away ? ' show' : ''}${unseen ? ' has-new' : ''}`} aria-label="Scroll to latest message"
        onClick={() => box.current.scrollTo({ top: box.current.scrollHeight, behavior: 'smooth' })}>
        <Icon name="down" size={16} width={2.2} />
        <span className="cnt">{unseen === 1 ? '1 new message' : `${unseen} new messages`}</span>
      </button>
    </div>
  );
}
