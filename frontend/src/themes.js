// Colour themes. Colours live in themes.css (Dark is the default in styles.css).
// `swatch` is only for the picker preview: [background, panel, accent 1, accent 2].
export const THEMES = [
  { id: 'dark', label: 'Dark', swatch: ['#1F1F1F', '#252526', '#0078D4', '#D97757'] },
  { id: 'light', label: 'Light', swatch: ['#F8F8F8', '#FFFFFF', '#0078D4', '#D97757'] },
  { id: 'sand', label: 'Warm Sand', swatch: ['#FAF6F0', '#FFFFFF', '#0F766E', '#C2410C'] },
  { id: 'violet', label: 'Violet Night', swatch: ['#1A1625', '#241E33', '#7C3AED', '#F472B6'] },
  { id: 'midnight', label: 'Midnight Blue', swatch: ['#0F172A', '#1E293B', '#0284C7', '#F472B6'] },
];

export const themeLabel = id => (THEMES.find(t => t.id === id) || THEMES[0]).label;

export function applyTheme(id) {
  const theme = THEMES.some(t => t.id === id) ? id : 'dark';
  if (theme === 'dark') delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = theme;
  return theme;
}

export function nextTheme(id) {
  const i = THEMES.findIndex(t => t.id === id);
  return THEMES[(i + 1) % THEMES.length].id;
}
