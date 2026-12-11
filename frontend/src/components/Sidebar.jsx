import { useEffect, useRef, useState } from 'react';
import { api, deleteCv, getCv, uploadCv } from '../api.js';
import { Icon } from './Icons.jsx';
import MultiSelect from './MultiSelect.jsx';
import { THEMES } from '../themes.js';

export const VIEWS = [
  ['chat', 'Chats', 'chat'], ['email', 'Email', 'mail'], ['calendar', 'Calendar', 'calendar'],
  ['notes', 'Notes & sticky notes', 'note'], ['maps', 'Maps', 'map'], ['jobs', 'Jobs', 'jobs'],
  ['code', 'Code with VS Code', 'code'], ['settings', 'Settings', 'settings'],
];
export const TITLES = Object.fromEntries(VIEWS.map(([v, t]) => [v, t]));

const Quick = ({ items, send, busy }) => (
  <div className="quick">{items.map(([label, text]) => (
    <button key={label} className="item" disabled={busy} onClick={() => send(text)}>
      <span className="grow"><span className="title">{label}</span></span>
    </button>
  ))}</div>
);

// ── Sections ──────────────────────────────────────────────────────────────────

function ChatsView({ chats, activeChat, onOpenChat }) {
  const [q, setQ] = useState('');
  const list = chats.filter(c => c.title.toLowerCase().includes(q.toLowerCase()));
  return (
    <section>
      <label className="sr" htmlFor="chatSearch">Search chats</label>
      <input className="inp" id="chatSearch" placeholder="Search chats…" value={q} onChange={e => setQ(e.target.value)} />
      <div className="group-t">Recent</div>
      <div className="list">
        {list.map(c => (
          <button key={c.id} className={`item${c.id === activeChat ? ' sel' : ''}`} onClick={() => onOpenChat(c.id)}>
            <Icon name="chat" size={14} className="ico" />
            <span className="grow"><span className="title">{c.title}</span><span className="sub">{new Date(c.updated).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' })}</span></span>
          </button>
        ))}
        {!list.length && <div className="empty-small">No chats yet.</div>}
      </div>
      <p className="hint">Old chats are saved in this browser. The agent's memory only covers the current chat.</p>
    </section>
  );
}

function EmailView({ send, prefill, busy }) {
  const [q, setQ] = useState('');
  return (
    <section>
      <Quick busy={busy} send={send} items={[
        ['Show my unread emails', 'Show my unread emails'], ['Show my inbox', 'Show my inbox'],
        ['Starred emails', 'Show my starred emails'], ['Read the latest email', 'Read my latest email'],
      ]} />
      <div className="group-t">Search mail</div>
      <form className="row" onSubmit={e => { e.preventDefault(); if (q.trim()) send(`Search my email for ${q.trim()}`); }}>
        <label className="sr" htmlFor="mailQ">Search mail</label>
        <input className="inp" id="mailQ" placeholder="e.g. invoice from Ali" value={q} onChange={e => setQ(e.target.value)} />
        <button className="btn primary" disabled={busy}>Search</button>
      </form>
      <button className="btn full" style={{ marginTop: 12 }} onClick={() => prefill('Email ')}>Write an email…</button>
      <p className="hint">Sending always waits for your “Yes”.</p>
    </section>
  );
}

function CalendarView({ send, busy }) {
  const today = new Date().toISOString().slice(0, 10);
  const [title, setTitle] = useState(''), [date, setDate] = useState(today), [time, setTime] = useState('15:00');
  return (
    <section>
      <Quick busy={busy} send={send} items={[
        ["Today's agenda", "What's on my calendar today?"], ["Tomorrow", "What's on my calendar tomorrow?"],
        ['Next meeting', 'When is my next meeting?'], ['This week', "What's on my calendar this week?"],
      ]} />
      <div className="group-t">Add event</div>
      <form onSubmit={e => { e.preventDefault(); if (title.trim()) { send(`Add "${title.trim()}" to my calendar on ${date} at ${time}`); setTitle(''); } }}>
        <label className="sr" htmlFor="evT">Event title</label>
        <input className="inp" id="evT" placeholder="e.g. Call with client" value={title} onChange={e => setTitle(e.target.value)} required />
        <div className="row" style={{ marginTop: 6 }}>
          <label className="sr" htmlFor="evD">Date</label><input className="inp" id="evD" type="date" value={date} onChange={e => setDate(e.target.value)} />
          <label className="sr" htmlFor="evH">Time</label><input className="inp" id="evH" type="time" value={time} onChange={e => setTime(e.target.value)} style={{ width: 110 }} />
        </div>
        <button className="btn primary full" style={{ marginTop: 8 }} disabled={busy}>Add to calendar</button>
      </form>
    </section>
  );
}

function NotesView({ send, busy, refreshKey, toast }) {
  const [tab, setTab] = useState('sticky');
  const [stickies, setStickies] = useState(null), [notes, setNotes] = useState(null);
  const [text, setText] = useState(''), [q, setQ] = useState('');
  const [saving, setSaving] = useState(false), [confirmId, setConfirmId] = useState(null), [deleting, setDeleting] = useState(null);

  // Sticky notes are saved straight through the backend (no chat round-trip), so they appear right away.
  const addSticky = async e => {
    e.preventDefault();
    const t = text.trim();
    if (!t || saving) return;
    setSaving(true);
    try {
      const note = await api('/api/sticky-notes', { method: 'POST', body: { text: t } });
      setStickies(s => [note, ...(s || []).filter(x => x.id !== note.id)]);
      setText('');
      toast?.('Sticky note added');
    } catch (err) {
      toast?.(`Couldn't add the note: ${err.message}`);
    } finally {
      setSaving(false);
    }
  };
  const removeSticky = async id => {
    setDeleting(id);
    try {
      await api(`/api/sticky-notes/${encodeURIComponent(id)}`, { method: 'DELETE' });
      setStickies(s => (s || []).filter(x => x.id !== id));
      toast?.('Sticky note deleted');
    } catch (err) {
      toast?.(`Couldn't delete the note: ${err.message}`);
    } finally {
      setDeleting(null); setConfirmId(null);
    }
  };
  useEffect(() => {
    api('/api/sticky-notes').then(setStickies).catch(() => setStickies([]));
    api('/api/notes').then(setNotes).catch(() => setNotes([]));
  }, [refreshKey]);
  const shownNotes = (notes || []).filter(n => !q || (n.title + n.text).toLowerCase().includes(q.toLowerCase()));
  return (
    <section>
      <div className="tabs" role="tablist" aria-label="Note type">
        {[['sticky', 'Sticky notes'], ['notes', 'My notes']].map(([k, l]) => (
          <button key={k} className={`tab${tab === k ? ' on' : ''}`} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>{l}</button>
        ))}
      </div>
      {tab === 'sticky' ? (
        <>
          <form className="row" style={{ marginBottom: 10 }} onSubmit={addSticky}>
            <label className="sr" htmlFor="stT">New sticky note</label>
            <input className="inp" id="stT" placeholder="Write a new sticky note…" value={text} onChange={e => setText(e.target.value)} disabled={saving} />
            <button className="btn primary" disabled={saving || !text.trim()}>{saving ? 'Adding…' : 'Add'}</button>
          </form>
          <div className="stickies">
            {(stickies || []).map(s => {
              const first = s.text.split('\n')[0].slice(0, 40);
              return (
                <div key={s.id} className="sticky-wrap">
                  <button className="mini-sticky" title="Ask the assistant to read this note" disabled={busy}
                    onClick={() => send(`Read my sticky note that says "${first}"`)}>{s.text}</button>
                  {confirmId === s.id ? (
                    <div className="sticky-confirm" role="group" aria-label={`Confirm deleting: ${first}`}>
                      <span>Delete this note?</span>
                      <div>
                        <button className="sc-yes" disabled={deleting === s.id} onClick={() => removeSticky(s.id)}>{deleting === s.id ? 'Deleting…' : 'Delete'}</button>
                        <button className="sc-no" disabled={deleting === s.id} onClick={() => setConfirmId(null)}>Cancel</button>
                      </div>
                    </div>
                  ) : (
                    <button className="sticky-del" aria-label={`Delete sticky note: ${first}`} title="Delete note" onClick={() => setConfirmId(s.id)}>
                      <Icon name="trash" size={14} width={2} />
                    </button>
                  )}
                </div>
              );
            })}
          </div>
          {stickies && !stickies.length && <div className="empty-small">No sticky notes found.</div>}
        </>
      ) : (
        <>
          <form className="row" style={{ marginBottom: 8 }} onSubmit={e => { e.preventDefault(); if (text.trim()) { send(`Take a note: ${text.trim()}`); setText(''); } }}>
            <label className="sr" htmlFor="ntT">New note</label>
            <input className="inp" id="ntT" placeholder="Take a quick note…" value={text} onChange={e => setText(e.target.value)} />
            <button className="btn primary" disabled={busy}>Save</button>
          </form>
          <label className="sr" htmlFor="ntQ">Filter notes</label>
          <input className="inp" id="ntQ" placeholder="Filter notes…" value={q} onChange={e => setQ(e.target.value)} />
          <div className="list" style={{ marginTop: 8 }}>
            {shownNotes.map(n => (
              <button key={n.id} className="item" onClick={() => send(`Read my note "${n.title}"`)}>
                <span className="grow"><span className="title">{n.title}</span><span className="sub">{n.text}</span></span><span className="time">{n.date}</span>
              </button>
            ))}
            {notes && !shownNotes.length && <div className="empty-small">No notes.</div>}
          </div>
          <button className="btn full" style={{ marginTop: 10 }} disabled={busy || !q} onClick={() => send(`Search my notes for ${q}`)}>Search by meaning</button>
        </>
      )}
    </section>
  );
}

const MODES = [['car', 'Car', 'driving'], ['motorbike', 'Motorbike', 'motorbike'], ['walking', 'Walking', 'walking'], ['bicycle', 'Bicycle', 'bicycle'], ['transit', 'Bus / train', 'bus or train']];

function MapsView({ send, busy, routes }) {
  const [from, setFrom] = useState('Gulberg, Lahore'), [to, setTo] = useState('Lahore Airport'), [mode, setMode] = useState('car');
  const go = (f, t, m) => send(`Pick me up from ${f} and drop me at ${t} by ${MODES.find(x => x[0] === m)?.[2] || 'car'}. How far is it?`);
  return (
    <section>
      <form onSubmit={e => { e.preventDefault(); go(from, to, mode); }}>
        <div className="row">
          <div style={{ flex: 1, minWidth: 0 }}>
            <label className="lbl" htmlFor="pick" style={{ marginTop: 0 }}>Pick-up</label>
            <input className="inp" id="pick" value={from} onChange={e => setFrom(e.target.value)} placeholder="Leave empty for your location" />
            <label className="lbl" htmlFor="drop">Drop-off</label>
            <input className="inp" id="drop" value={to} onChange={e => setTo(e.target.value)} required />
          </div>
          <button type="button" className="swap" aria-label="Swap pick-up and drop-off" onClick={() => { setFrom(to); setTo(from); }}><Icon name="swap" size={16} width={2} /></button>
        </div>
        <span className="lbl">Travel by</span>
        <div className="modes" role="radiogroup" aria-label="Travel mode">
          {MODES.map(([k, label]) => (
            <button key={k} type="button" className={`mode${mode === k ? ' on' : ''}`} role="radio" aria-checked={mode === k} aria-label={label} title={label} onClick={() => setMode(k)}>
              <Icon name={k} size={18} />
            </button>
          ))}
        </div>
        <button className="btn primary full" style={{ marginTop: 14 }} disabled={busy}>Get route &amp; distance</button>
      </form>
      <div className="group-t">Recent routes</div>
      <div className="list">
        {routes.map((r, i) => (
          <button key={i} className="item" disabled={busy} onClick={() => send(`Pick me up from ${r.from} and drop me at ${r.to}. How far is it?`)}>
            <span className="grow"><span className="title">{r.from || 'My location'} → {r.to}</span><span className="sub">{r.summary}</span></span>
          </button>
        ))}
        {!routes.length && <div className="empty-small">No routes yet.</div>}
      </div>
    </section>
  );
}

const LEVEL_LABEL = { '': 'Any level', internship: 'Internship', entry: 'Entry level', associate: 'Associate', senior: 'Senior', director: 'Director' };
const ACCEPT = '.pdf,.docx,.txt';

function ResumeDrop({ profile, setProfile, onRoles, toast }) {
  const [over, setOver] = useState(false);
  const [uploading, setUploading] = useState(null);   // { name, controller }
  const [error, setError] = useState('');
  const picker = useRef(null);
  const depth = useRef(0);

  const upload = async file => {
    if (!file) return;
    if (!/\.(pdf|docx|txt)$/i.test(file.name)) { setError('Please drop a PDF, Word (.docx) or .txt file.'); return; }
    if (file.size > 10_000_000) { setError('That file is larger than 10 MB.'); return; }
    const controller = new AbortController();
    setError(''); setUploading({ name: file.name, controller });
    try {
      const p = await uploadCv(file, controller.signal);
      setProfile(p); onRoles(p);
      toast('Resume added');
    } catch (e) {
      if (e.name !== 'AbortError') setError(e.message);
    } finally {
      setUploading(null);
    }
  };

  const remove = async () => {
    try { await deleteCv(); } catch { /* already gone */ }
    setProfile(null); onRoles(null);
    toast('Resume removed');
  };

  const dragProps = {
    onDragEnter: e => { e.preventDefault(); depth.current++; setOver(true); },
    onDragOver: e => { e.preventDefault(); e.dataTransfer.dropEffect = 'copy'; },
    onDragLeave: () => { depth.current = Math.max(0, depth.current - 1); if (!depth.current) setOver(false); },
    onDrop: e => { e.preventDefault(); depth.current = 0; setOver(false); upload(e.dataTransfer.files?.[0]); },
  };

  if (uploading) {
    return (
      <div className="drop busy" aria-live="polite">
        <span className="spin" />
        <span className="grow"><b>Reading {uploading.name}…</b><span>Finding your role, level and skills</span></span>
        <button className="p-btn" aria-label="Cancel upload" title="Cancel" onClick={() => uploading.controller.abort()}><Icon name="close" size={16} width={2} /></button>
      </div>
    );
  }

  if (profile) {
    return (
      <div className="cv-card" {...dragProps}>
        <div className="cv-top">
          <span className="cv-ico" aria-hidden="true"><Icon name="note" size={18} /></span>
          <span className="grow">
            <b title={profile.file}>{profile.file}</b>
            <span>{[profile.name, profile.title].filter(Boolean).join(' · ') || 'Resume ready'}</span>
          </span>
          <button className="p-btn" aria-label="Remove resume" title="Remove resume" onClick={remove}><Icon name="close" size={16} width={2} /></button>
        </div>
        {(profile.experience || profile.years > 0) && (
          <div className="cv-meta">{LEVEL_LABEL[profile.experience] || ''}{profile.years > 0 ? ` · ${profile.years} yrs experience` : ''}</div>
        )}
        {profile.skills?.length > 0 && <div className="chips">{profile.skills.map(s => <span key={s} className="chip-s">{s}</span>)}</div>}
        <button className="link-btn" onClick={() => picker.current.click()}>Replace resume</button>
        <input ref={picker} type="file" accept={ACCEPT} hidden onChange={e => { upload(e.target.files[0]); e.target.value = ''; }} />
        {over && <div className="drop-overlay">Drop to replace</div>}
      </div>
    );
  }

  return (
    <>
      <button type="button" className={`drop${over ? ' over' : ''}`} onClick={() => picker.current.click()} {...dragProps}
        aria-label="Add your resume: drop a file here or click to browse">
        <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M12 16V4M7 9l5-5 5 5" /><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" />
        </svg>
        <b>{over ? 'Drop your resume' : 'Drop your resume here'}</b>
        <span>or click to browse · PDF, DOCX or TXT</span>
      </button>
      <input ref={picker} type="file" accept={ACCEPT} hidden onChange={e => { upload(e.target.files[0]); e.target.value = ''; }} />
      {error && <div className="out-err" role="alert">{error}</div>}
    </>
  );
}

const LOCATIONS = [
  'Remote', 'Pakistan', 'Lahore', 'Karachi', 'Islamabad', 'Rawalpindi', 'Faisalabad', 'Multan', 'Peshawar',
  'United Arab Emirates', 'Dubai', 'Saudi Arabia', 'Qatar', 'United Kingdom', 'Germany', 'United States', 'Canada', 'Australia',
];
const LEVEL_OPTIONS = Object.entries(LEVEL_LABEL).filter(([v]) => v).map(([value, label]) => ({ value, label }));
const WORK_OPTIONS = [{ value: 'remote', label: 'Remote' }, { value: 'hybrid', label: 'Hybrid' }, { value: 'onsite', label: 'On-site' }];
const PLATFORM_OPTIONS = [{ value: 'linkedin', label: 'LinkedIn' }, { value: 'indeed', label: 'Indeed' }, { value: 'rozee', label: 'Rozee.pk' }];
const POSTED_OPTIONS = [{ value: 'day', label: 'Last 24 hours' }, { value: 'week', label: 'Last week' }, { value: 'month', label: 'Last month' }];

/** The resume's city first (e.g. "Lahore, Punjab - Pakistan" → "Lahore"), then the usual list. */
function locationOptions(profile) {
  const fromCv = (profile?.location || '').split(/[,-]/)[0].trim();
  const list = fromCv && !LOCATIONS.some(l => l.toLowerCase() === fromCv.toLowerCase()) ? [fromCv, ...LOCATIONS] : LOCATIONS;
  return list.map(l => ({ value: l, label: l }));
}

function JobsView({ send, busy, toast, runRequest }) {
  const [profile, setProfile] = useState(null);
  const [kw, setKw] = useState('');
  const [locations, setLocations] = useState([]);
  const [levels, setLevels] = useState([]);
  const [workTypes, setWorkTypes] = useState([]);
  const [posted, setPosted] = useState(['week']);

  const applyProfile = p => {
    setKw(p?.roles?.[0] || '');
    setLevels(p?.experience ? [p.experience] : []);
    const city = (p?.location || '').split(/[,-]/)[0].trim();
    if (city && !locations.length) setLocations([LOCATIONS.find(l => l.toLowerCase() === city.toLowerCase()) || city]);
  };
  useEffect(() => { getCv().then(r => { setProfile(r.profile); if (r.profile) applyProfile(r.profile); }).catch(() => {}); }, []);   // eslint-disable-line react-hooks/exhaustive-deps

  const ALL = PLATFORM_OPTIONS.map(o => o.value);
  // platforms: every site (one click) or a single site.
  const search = (platforms = ALL) => {
    if (!kw.trim() || busy) return;
    const where = locations.length ? locations.join(', ') : 'anywhere';
    const names = PLATFORM_OPTIONS.filter(o => platforms.includes(o.value)).map(o => o.label);
    const onSites = names.length === 1 ? names[0] : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`;
    runRequest(
      `Find ${kw.trim()} jobs in ${where} on ${onSites}${profile ? ' and score them against my resume' : ''}`,
      () => api('/api/jobs/search', { method: 'POST', body: { keywords: kw.trim(), locations, experience: levels, work_type: workTypes, posted_within: posted[0] || '', platforms } }),
    );
  };

  return (
    <section>
      <ResumeDrop profile={profile} setProfile={setProfile} onRoles={applyProfile} toast={toast} />

      <form onSubmit={e => { e.preventDefault(); search(); }}>
        <label className="lbl" htmlFor="jobKw">Role keyword{profile?.roles?.length ? ' (from your resume)' : ''}</label>
        <input className="inp" id="jobKw" value={kw} onChange={e => setKw(e.target.value)} placeholder="e.g. Python Developer" required />
        {profile?.roles?.length > 1 && (
          <div className="chips" aria-label="Other roles that fit your resume">
            {profile.roles.map(r => <button key={r} type="button" className={`chip-s pick${kw === r ? ' on' : ''}`} onClick={() => setKw(r)}>{r}</button>)}
          </div>
        )}
        <MultiSelect label="Locations" placeholder="Anywhere" options={locationOptions(profile)} value={locations} onChange={setLocations} max={4} searchable />
        <div className="ms-row">
          <MultiSelect label="Experience level" placeholder="Any level" options={LEVEL_OPTIONS} value={levels} onChange={setLevels} />
          <MultiSelect label="Work type" placeholder="Any type" options={WORK_OPTIONS} value={workTypes} onChange={setWorkTypes} />
        </div>
        <MultiSelect label="Date posted" placeholder="Any time" options={POSTED_OPTIONS} value={posted} onChange={setPosted} single />
        <button className="btn primary full" style={{ marginTop: 12 }} disabled={busy || !kw.trim()}>
          {profile ? 'Search all job sites & score against my resume' : 'Search all job sites'}
        </button>
        <div className="lbl" id="oneSite">Or search one site</div>
        <div className="site-btns" role="group" aria-labelledby="oneSite">
          {PLATFORM_OPTIONS.map(o => (
            <button key={o.value} type="button" className={`btn site-${o.value}`} disabled={busy || !kw.trim()}
              aria-label={`Search ${o.label} only`} onClick={() => search([o.value])}>{o.label}</button>
          ))}
        </div>
      </form>
      <p className="hint">The experience level filter only applies to LinkedIn. Rozee.pk lists jobs in Pakistan only.</p>
      {!profile && <p className="hint">Add your resume to get a match % for every job.</p>}
      <div className="group-t">Alerts</div>
      <Quick busy={busy} send={send} items={[['List my job alerts', 'List my job alerts'], ['Check alerts now', 'Check my job alerts now']]} />
      <p className="hint">The agent never applies for jobs. It only finds, scores and writes cover letters.</p>
    </section>
  );
}

function CodeView({ send, busy, projects }) {
  const [folder, setFolder] = useState('D:\\AgentDemo'), [file, setFile] = useState('index.html');
  const [desc, setDesc] = useState(''), [runIt, setRunIt] = useState(true);
  return (
    <section>
      <form onSubmit={e => {
        e.preventDefault();
        if (!desc.trim()) return;
        send(`Create a folder ${folder} and make ${file} in VS Code: ${desc.trim()}. Save it${runIt ? ', run it and show me the output' : ''}.`);
      }}>
        <label className="lbl" htmlFor="cF" style={{ marginTop: 0 }}>Folder</label>
        <input className="inp" id="cF" value={folder} onChange={e => setFolder(e.target.value)} required />
        <label className="lbl" htmlFor="cN">File name</label>
        <input className="inp" id="cN" value={file} onChange={e => setFile(e.target.value)} required />
        <label className="lbl" htmlFor="cD">What should it do?</label>
        <textarea className="inp" id="cD" value={desc} onChange={e => setDesc(e.target.value)} placeholder="e.g. A landing page with a hero section and an orange button" required />
        <label className="check"><input type="checkbox" checked={runIt} onChange={e => setRunIt(e.target.checked)} /> Run it and show the output</label>
        <button className="btn primary full" style={{ marginTop: 12 }} disabled={busy}>Build with VS Code</button>
      </form>
      <div className="group-t">Recent files</div>
      <div className="list">
        {projects.map(p => (
          <button key={p} className="item" disabled={busy} onClick={() => send(`Open ${p} in VS Code`)}>
            <Icon name="code" size={14} className="ico" />
            <span className="grow"><span className="title">{p.split(/[\\/]/).pop()}</span><span className="sub">{p}</span></span>
          </button>
        ))}
        {!projects.length && <div className="empty-small">No files yet.</div>}
      </div>
    </section>
  );
}

function SettingsView({ status, prefs, setPrefs, send, busy, onNewChat, theme, setTheme }) {
  const [name, setName] = useState('');
  const Switch = ({ k, label, sub }) => (
    <div className="setting"><span>{label}{sub && <small>{sub}</small>}</span>
      <span className="switch"><input type="checkbox" aria-label={label} checked={!!prefs[k]} onChange={e => setPrefs({ ...prefs, [k]: e.target.checked })} /><i /></span></div>
  );
  return (
    <section>
      <div className="group-t" id="themeT">Theme</div>
      <div className="theme-grid" role="radiogroup" aria-labelledby="themeT">
        {THEMES.map(t => (
          <button key={t.id} type="button" role="radio" aria-checked={theme === t.id} className={`theme-opt${theme === t.id ? ' on' : ''}`} onClick={() => setTheme(t.id)}>
            <span className="theme-sw" style={{ background: t.swatch[0] }} aria-hidden="true">
              <b style={{ background: t.swatch[1] }} /><i style={{ background: t.swatch[2] }} /><i style={{ background: t.swatch[3] }} />
            </span>
            {t.label}
          </button>
        ))}
      </div>
      <div className="group-t">Assistant</div>
      <form className="setting" onSubmit={e => { e.preventDefault(); if (name.trim()) { send(`Your name is ${name.trim()}`); setName(''); } }}>
        <label htmlFor="agentName">Rename assistant</label>
        <span className="row"><input className="sel-inp" id="agentName" placeholder={status?.assistant_name || 'Name'} value={name} onChange={e => setName(e.target.value)} />
          <button className="btn" disabled={busy || !name.trim()}>Save</button></span>
      </form>
      <Switch k="speak" label="Speak replies" sub="Read answers aloud" />
      <Switch k="autoSend" label="Send voice right away" sub="Off: put the words in the box first" />
      <div className="group-t">Running on</div>
      <div className="setting"><span>AI model</span><span className="time">{status?.llm || '…'}</span></div>
      <div className="setting"><span>Speech to text</span><span className="time">{status?.stt || '…'}</span></div>
      <div className="setting"><span>Voice</span><span className="time">{status?.tts || '…'}</span></div>
      <div className="setting"><span>Tools</span><span className="time">{status?.tools ?? '…'}</span></div>
      <p className="hint">Models, voice and other settings live in backend/.env.</p>
      <button className="btn full" style={{ marginTop: 8 }} onClick={onNewChat}>Start a new chat</button>
    </section>
  );
}

// ── Panel shell ───────────────────────────────────────────────────────────────

export default function Sidebar(props) {
  const { view, onClose, onNewChat } = props;
  const body = {
    chat: <ChatsView {...props} />, email: <EmailView {...props} />, calendar: <CalendarView {...props} />,
    notes: <NotesView {...props} />, maps: <MapsView {...props} />, jobs: <JobsView {...props} />,
    code: <CodeView {...props} />, settings: <SettingsView {...props} />,
  }[view];
  return (
    <aside className="sidebar" aria-labelledby="sideTitle">
      <div className="p-head">
        <h2 id="sideTitle">{TITLES[view]}</h2>
        {view === 'chat' && <button className="p-btn" aria-label="New chat" title="New chat" onClick={onNewChat}><Icon name="plus" size={16} width={2} /></button>}
        <button className="p-btn" aria-label="Close left panel" title="Close panel (Ctrl+B)" onClick={onClose}><Icon name="close" size={16} width={2} /></button>
      </div>
      <div className="p-body">{body}</div>
    </aside>
  );
}
