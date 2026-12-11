import { useCallback, useEffect, useState } from 'react';
import { store } from '../api.js';

export const SIZES = { lw: 280, rw: 320, lMin: 200, lMax: 520, rMin: 240, rMax: 520 };

/** Left/right panel widths, open state and the active left-panel view (remembered). */
export function useLayout() {
  const [layout, setLayout] = useState(() => {
    const saved = { lw: SIZES.lw, rw: SIZES.rw, lOpen: true, rOpen: true, view: 'chat', ...store.get('layout', {}) };
    if (window.innerWidth < 1100) saved.rOpen = false;
    if (window.innerWidth < 760) saved.lOpen = false;
    return saved;
  });
  useEffect(() => { store.set('layout', layout); }, [layout]);

  const update = useCallback(patch => setLayout(l => ({ ...l, ...(typeof patch === 'function' ? patch(l) : patch) })), []);
  const toggleLeft = useCallback(force => update(l => ({ lOpen: force ?? !l.lOpen })), [update]);
  const toggleRight = useCallback(force => update(l => ({ rOpen: force ?? !l.rOpen })), [update]);
  // Activity bar: click a section to open it; click it again to close the panel.
  const openView = useCallback(view => update(l => (l.view === view && l.lOpen ? { lOpen: false } : { view, lOpen: true })), [update]);
  const showView = useCallback(view => update({ view, lOpen: true }), [update]);

  return { layout, update, toggleLeft, toggleRight, openView, showView };
}
