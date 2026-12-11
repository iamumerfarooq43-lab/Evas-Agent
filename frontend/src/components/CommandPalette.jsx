import { useEffect, useRef, useState } from 'react';

/** Ctrl+K command palette. commands: [{label, hint, run}] */
export default function CommandPalette({ open, onClose, commands }) {
  const [q, setQ] = useState('');
  const [sel, setSel] = useState(0);
  const input = useRef(null);

  useEffect(() => { if (open) { setQ(''); setSel(0); setTimeout(() => input.current?.focus(), 0); } }, [open]);
  if (!open) return null;

  const items = commands.filter(c => c.label.toLowerCase().includes(q.toLowerCase()));
  const pick = c => { onClose(); c.run(); };
  const onKey = e => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setSel(s => Math.min(s + 1, items.length - 1)); }
    if (e.key === 'ArrowUp') { e.preventDefault(); setSel(s => Math.max(s - 1, 0)); }
    if (e.key === 'Enter' && items[sel]) pick(items[sel]);
    else if (e.key === 'Enter' && q.trim()) { onClose(); commands.ask(q.trim()); }
    if (e.key === 'Escape') onClose();
  };

  return (
    <div className="palette-wrap open" onClick={e => e.target === e.currentTarget && onClose()}>
      <div className="palette" role="dialog" aria-label="Command palette">
        <label htmlFor="pq" className="sr">Search commands</label>
        <input id="pq" ref={input} placeholder="Type a command, or press Enter to ask the agent…" value={q}
          onChange={e => { setQ(e.target.value); setSel(0); }} onKeyDown={onKey} />
        <ul>
          {items.map((c, i) => (
            <li key={c.label}><button className={i === sel ? 'sel' : ''} onClick={() => pick(c)}>{c.label}<small>{c.hint}</small></button></li>
          ))}
          {!items.length && q && (
            <li><button className="sel" onClick={() => pick({ run: () => commands.ask(q) })}>Ask the agent: “{q}”<small>Enter</small></button></li>
          )}
        </ul>
      </div>
    </div>
  );
}
