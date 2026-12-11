import { useEffect, useState } from 'react';
import { api } from '../api.js';

// ── Plain tool output (any tool without a special card) ──────────────────────
export function OutputCard({ name, output }) {
  const [open, setOpen] = useState(false);
  const lines = (output || '').split('\n');
  const long = lines.length > 8 || output.length > 600;
  const shown = open || !long ? output : lines.slice(0, 8).join('\n').slice(0, 600) + ' …';
  return (
    <div className="card">
      <div className="card-h"><span>{name.replace(/_/g, ' ')} · result</span><span>{name}</span></div>
      <div className="card-b"><pre className="out-pre">{shown}</pre>
        {long && <button className="btn" style={{ marginTop: 10 }} onClick={() => setOpen(o => !o)}>{open ? 'Show less' : 'Show all'}</button>}
      </div>
    </div>
  );
}

// ── Maps ──────────────────────────────────────────────────────────────────────
const MODE_LABEL = { driving: 'By car', walking: 'Walking', bicycling: 'By bicycle', transit: 'Public transport', two_wheeler: 'By motorbike' };

export function MapCard({ args, output }) {
  const from = args.origin || '', to = args.destination || '';
  const distance = output.match(/:\s*([\d.,]+\s*(?:km|m|mi|ft))\b/)?.[1];
  const duration = output.match(/about ([^.]+)\./)?.[1];
  const mode = args.mode || 'driving';
  const embed = `https://maps.google.com/maps?${new URLSearchParams({ saddr: from || 'My location', daddr: to, output: 'embed' })}`;
  const link = `https://www.google.com/maps/dir/?${new URLSearchParams({ api: 1, origin: from, destination: to, travelmode: mode === 'two_wheeler' ? 'driving' : mode })}`;
  return (
    <div className="card">
      <div className="card-h"><span>Google Maps · Route</span><span>{MODE_LABEL[mode] || mode}</span></div>
      <div className="map"><iframe title={`Map from ${from} to ${to}`} src={embed} loading="lazy" referrerPolicy="no-referrer-when-downgrade" /></div>
      <div className="card-b">
        <div className="places">
          <span><i style={{ background: '#4DAAFC' }} />Pick-up: {from || 'your current location'}</span>
          <span><i style={{ background: '#D97757' }} />Drop-off: {to}</span>
        </div>
        {(distance || duration) ? (
          <div className="stats">
            {distance && <div className="stat"><b>{distance}</b><span>Distance</span></div>}
            {duration && <div className="stat"><b>{duration}</b><span>{MODE_LABEL[mode] || 'Travel time'}</span></div>}
          </div>
        ) : <div className="mail-body">{output}</div>}
        <div className="btn-row"><a className="btn primary" href={link} target="_blank" rel="noreferrer">Open in Google Maps</a></div>
      </div>
    </div>
  );
}

// ── Sticky note ───────────────────────────────────────────────────────────────
export function StickyCard({ text }) {
  return <div className="sticky"><small>Sticky note · just now</small>{text}</div>;
}

// ── Code (VS Code + browser preview) ──────────────────────────────────────────
function highlight(code) {
  return code.split('\n').map((line, i) => {
    let h = line.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    h = h.replace(/("[^"]*")/g, '<span class=s>$1</span>').replace(/(&lt;\/?[a-zA-Z0-9]+)/g, '<span class=t>$1</span>');
    return <span key={i} className="l" dangerouslySetInnerHTML={{ __html: h || ' ' }} />;
  });
}

export function codeFilePath(args, output) {
  const m = output.match(/Saved (.+?) \(\d+ lines\) in (.+?)(?:, opened|\. \(VS Code|\.\s*$|\n)/m);
  if (m) return `${m[2].replace(/[\\/]+$/, '')}\\${m[1]}`;
  if (args.path) return args.path;
  if (args.folder && args.filename) return `${args.folder.replace(/[\\/]+$/, '')}\\${args.filename}`;
  return null;
}

export function CodeCard({ args, output, onSend, onPrefill, onToast }) {
  const path = codeFilePath(args, output);
  const name = path ? path.split(/[\\/]/).pop() : args.filename || 'file';
  const isHtml = /\.html?$/i.test(name);
  const [file, setFile] = useState(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    if (!path || /couldn't|can only|won't|special characters/.test(output)) return;
    api(`/api/code/file?path=${encodeURIComponent(path)}`).then(setFile).catch(() => setFile(null));
  }, [path, output]);

  const steps = [];
  if (args.action === 'create' || args.action === 'new_project') steps.push('Folder ready');
  if (/Saved /.test(output)) steps.push('File written');
  if (/opened in VS Code|Opened .* in VS Code/i.test(output)) steps.push('Opened in VS Code');
  if (/in the browser/.test(output)) steps.push('Running in browser');
  if (/ran successfully/.test(output)) steps.push('Script ran');
  const errors = output.match(/has (\d+) error/)?.[1];
  const failed = !steps.length;

  return (
    <div className="card">
      <div className="card-h"><span>VS Code · {name}</span><span>code</span></div>
      <div className="card-b">
        {steps.length > 0 && <ol className="steps">{steps.map(s => <li key={s}>{s}</li>)}</ol>}
        {file && (
          <div className="code-view">
            <div className="code-tabs"><span className="ctab"><i />{file.name}</span><span className="path">{file.path}</span></div>
            <pre><code>{highlight(file.content)}</code></pre>
          </div>
        )}
        {isHtml && file && /in the browser/.test(output) && (
          <div className="browser">
            <div className="bbar"><span className="dots"><i /><i /><i /></span><span className="url">{'file:///' + path.replace(/\\/g, '/')}</span></div>
            <iframe key={reload} title={`Output of ${name}`} sandbox="allow-scripts allow-modals" src={`/api/code/preview?path=${encodeURIComponent(path)}`} />
          </div>
        )}
        {errors ? <div className="out-err">⚠ {errors} error(s) in the page. Ask me to fix them.</div>
          : /No errors/.test(output) ? <div className="out-ok">✓ No console errors</div> : null}
        {(failed || /ran successfully|failed \(exit/.test(output)) && <pre className="out-pre" style={{ marginTop: 10 }}>{output}</pre>}
        {path && !failed && (
          <div className="btn-row">
            <button className="btn primary" onClick={() => onSend(`Open ${path} in VS Code`)}>Open in VS Code</button>
            {isHtml && <button className="btn" onClick={() => { setReload(r => r + 1); onToast('Preview reloaded'); }}>Reload preview</button>}
            <button className="btn" onClick={() => onSend(`Run ${path}`)}>Run</button>
            <button className="btn" onClick={() => onPrefill(`In ${path}, `)}>Edit…</button>
          </div>
        )}
      </div>
    </div>
  );
}

// ── Confirmation (send email, run script, overwrite file…) ────────────────────
export function ConfirmCard({ prompt, state, onAnswer }) {
  return (
    <div className="card confirm">
      <div className="card-h"><span>Waiting for your OK</span><span>confirm</span></div>
      <div className="card-b">
        <div className="mail-body" style={{ marginTop: 0 }}>{prompt}</div>
        {state === 'open' ? (
          <div className="btn-row">
            <button className="btn primary" onClick={() => onAnswer('yes')}>Yes, do it</button>
            <button className="btn" onClick={() => onAnswer('cancel')}>Cancel</button>
          </div>
        ) : (
          <div className="result" style={{ color: state === 'yes' ? 'var(--green)' : 'var(--muted)' }}>
            {state === 'yes' ? '✓ Confirmed' : state === 'cancel' ? 'Cancelled' : 'Expired: you moved on to something else.'}
          </div>
        )}
      </div>
    </div>
  );
}

/** Pick the right card for one tool call. */
export function ToolCard({ tool, onSend, onPrefill, onToast }) {
  const { name, args = {}, output = '' } = tool;
  const action = (args.action || '').toLowerCase();
  if (name === 'maps' && !['place', 'find', 'search', 'open'].includes(action) && args.destination) return <MapCard args={args} output={output} />;
  if (name === 'sticky_notes' && ['write', 'add', 'create', 'new'].includes(action) && args.text && /Wrote|typed/.test(output)) return <StickyCard text={args.text} />;
  if (name === 'code' && action !== 'read') return <CodeCard args={args} output={output} onSend={onSend} onPrefill={onPrefill} onToast={onToast} />;
  return <OutputCard name={name} output={output} />;
}
