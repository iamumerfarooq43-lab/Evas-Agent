import { useEffect, useState } from 'react';
import { api } from '../api.js';
import { Icon } from './Icons.jsx';

const fmtTime = iso => new Date(iso).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
const isToday = iso => new Date(iso).toDateString() === new Date().toDateString();

export default function RightPanel({ onClose, refreshKey, log, send, busy }) {
  const [todos, setTodos] = useState([]);
  const [reminders, setReminders] = useState([]);

  useEffect(() => {
    const load = () => {
      api('/api/todos').then(setTodos).catch(() => {});
      api('/api/reminders').then(setReminders).catch(() => {});
    };
    load();
    const id = setInterval(load, 60000);
    return () => clearInterval(id);
  }, [refreshKey]);

  const toggle = async id => {
    try {
      const item = await api(`/api/todos/${id}/toggle`, { method: 'POST', body: {} });
      setTodos(list => list.map(t => (t.id === id ? item : t)));
    } catch { /* ignore */ }
  };

  const open = todos.filter(t => !t.done);
  const upcoming = reminders.slice(0, 6);

  return (
    <aside className="side" aria-labelledby="rightTitle">
      <div className="p-head">
        <h2 id="rightTitle">Today</h2>
        <button className="p-btn" aria-label="Close right panel" title="Close panel (Ctrl+Alt+B)" onClick={onClose}><Icon name="close" size={16} width={2} /></button>
      </div>
      <div className="p-body">
        <button className="btn primary full" style={{ marginBottom: 12 }} disabled={busy} onClick={() => send('Brief me on my day')}>Brief me on my day</button>

        <div className="box">
          <div className="box-t"><span>Reminders</span><span>{reminders.length}</span></div>
          {upcoming.map(r => (
            <div className="rem" key={r.id}><span>{isToday(r.when) ? fmtTime(r.when) : new Date(r.when).toLocaleDateString([], { day: 'numeric', month: 'short' })}</span><span>{r.text}</span></div>
          ))}
          {!reminders.length && <div className="empty-small">No reminders. Say “remind me…”.</div>}
        </div>

        <div className="box">
          <div className="box-t"><span>To-dos</span><span>{open.length} open</span></div>
          {todos.slice(0, 12).map(t => (
            <label className="todo" key={t.id}>
              <input type="checkbox" checked={!!t.done} onChange={() => toggle(t.id)} />
              <span>{t.text}{t.due ? ` (due ${t.due})` : ''}</span>
            </label>
          ))}
          {!todos.length && <div className="empty-small">No to-dos. Say “add … to my to-do list”.</div>}
        </div>

        <div className="box">
          <div className="box-t"><span>Activity</span><span>live</span></div>
          <div className="log">
            {log.map(l => <div key={l.id}><time>{l.time}</time><span className={l.cls}>{l.text}</span></div>)}
          </div>
        </div>
      </div>
    </aside>
  );
}
