import { useRef, useState } from 'react';

/**
 * Drag handle between panels (like VS Code). Hold and drag to resize,
 * drag very small to close, double-click to reset, arrow keys to nudge.
 * dir = +1 for a left panel, -1 for a right panel.
 */
export default function Sash({ id, label, width, dir, min, max, def, onResize, onClose, onToast }) {
  const [drag, setDrag] = useState(false);
  const [snap, setSnap] = useState(false);
  const snapRef = useRef(false);

  const onPointerDown = e => {
    e.preventDefault();
    const x0 = e.clientX, w0 = width, el = e.currentTarget;
    el.setPointerCapture(e.pointerId);
    setDrag(true);
    document.body.classList.add('resizing');
    const move = ev => {
      const w = w0 + dir * (ev.clientX - x0);
      snapRef.current = w < min - 70;
      setSnap(snapRef.current);
      onResize(Math.max(min, Math.min(max, w)));
    };
    const up = () => {
      el.removeEventListener('pointermove', move);
      el.removeEventListener('pointerup', up);
      document.body.classList.remove('resizing');
      setDrag(false); setSnap(false);
      if (snapRef.current) { onResize(def); onClose(); onToast('Panel closed · use the buttons at the top to reopen'); }
      snapRef.current = false;
    };
    el.addEventListener('pointermove', move);
    el.addEventListener('pointerup', up);
  };

  const onKeyDown = e => {
    if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
    e.preventDefault();
    onResize(Math.max(min, Math.min(max, width + (e.key === 'ArrowRight' ? 16 : -16) * dir)));
  };

  return (
    <div id={id} className={`sash${drag ? ' drag' : ''}${snap ? ' snap' : ''}`} role="separator" aria-orientation="vertical"
      aria-label={label} aria-valuenow={width} aria-valuemin={min} aria-valuemax={max} tabIndex={0}
      title="Drag to resize · double-click to reset"
      onPointerDown={onPointerDown} onDoubleClick={() => { onResize(def); onToast('Panel size reset'); }} onKeyDown={onKeyDown} />
  );
}
