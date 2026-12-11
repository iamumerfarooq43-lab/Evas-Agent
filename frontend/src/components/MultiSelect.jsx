import { useEffect, useId, useRef, useState } from 'react';

/**
 * Dropdown with checkboxes.
 *   options: [{ value, label }]   value: string[]   onChange(string[])
 *   single:  only one choice (radio-style) · max: limit the number of picks
 *   searchable: show a filter box inside the menu
 */
export default function MultiSelect({ label, placeholder, options, value, onChange, single = false, max, searchable = false }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState('');
  const root = useRef(null);
  const id = useId();

  useEffect(() => {
    if (!open) return;
    const onDown = e => { if (!root.current?.contains(e.target)) setOpen(false); };
    const onKey = e => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey); };
  }, [open]);

  const toggle = v => {
    if (single) { onChange(value[0] === v ? [] : [v]); setOpen(false); return; }
    if (value.includes(v)) onChange(value.filter(x => x !== v));
    else if (!max || value.length < max) onChange([...value, v]);
  };

  const labels = options.filter(o => value.includes(o.value)).map(o => o.label);
  const summary = !labels.length ? placeholder : labels.length <= 2 ? labels.join(', ') : `${labels.slice(0, 2).join(', ')} +${labels.length - 2}`;
  const shown = options.filter(o => !q || o.label.toLowerCase().includes(q.toLowerCase()));
  const full = max && value.length >= max;

  return (
    <div className={`ms${open ? ' open' : ''}`} ref={root}>
      <span className="lbl" id={`${id}-l`}>{label}</span>
      <button type="button" className={`ms-btn${labels.length ? ' has' : ''}`} aria-haspopup="listbox" aria-expanded={open}
        aria-labelledby={`${id}-l ${id}-v`} onClick={() => setOpen(o => !o)}>
        <span id={`${id}-v`} className="ms-val">{summary}</span>
        {labels.length > 1 && !single && <span className="ms-count">{labels.length}</span>}
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M6 9l6 6 6-6" /></svg>
      </button>
      {open && (
        <div className="ms-menu" role="listbox" aria-multiselectable={!single} aria-labelledby={`${id}-l`}>
          {searchable && (
            <input className="inp ms-search" placeholder="Search…" value={q} onChange={e => setQ(e.target.value)} aria-label={`Search ${label}`} autoFocus />
          )}
          <div className="ms-list">
            {shown.map(o => {
              const on = value.includes(o.value);
              return (
                <label key={o.value} className={`ms-opt${on ? ' on' : ''}${!on && full ? ' off' : ''}`}>
                  <input type={single ? 'radio' : 'checkbox'} name={single ? id : undefined} checked={on} disabled={!on && full} onChange={() => toggle(o.value)} />
                  <span>{o.label}</span>
                </label>
              );
            })}
            {!shown.length && <div className="empty-small">No match</div>}
          </div>
          <div className="ms-foot">
            <span>{max && !single ? `${value.length}/${max} selected` : single ? 'Pick one' : `${value.length} selected`}</span>
            {value.length > 0 && <button type="button" className="link-btn" style={{ marginTop: 0 }} onClick={() => onChange([])}>Clear</button>}
          </div>
        </div>
      )}
    </div>
  );
}
