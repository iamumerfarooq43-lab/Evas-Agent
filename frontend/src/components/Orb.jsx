import { useEffect, useRef } from 'react';

// Orb colours come from the theme's CSS variables (Dark: orange #D97757 + blue #4DAAFC).
function themeColors() {
  const css = getComputedStyle(document.documentElement);
  const v = (name, fallback) => {
    const value = css.getPropertyValue(name).trim();
    return /^#[0-9a-f]{6}$/i.test(value) ? value : fallback;
  };
  const claude = v('--claude', '#D97757'), claudeHi = v('--claude-hi', '#E8957A');
  const blue = v('--blue', '#0078D4'), blueHi = v('--blue-hi', '#4DAAFC'), orb3 = v('--orb-3', '#F4B18F');
  // Light themes use darker "-hi" text colours; the orb keeps the bright accents there.
  const light = (css.getPropertyValue('color-scheme') || '').includes('light');
  const glowHi = light ? orb3 : claudeHi;
  return {
    idle: [claude, glowHi, light ? blue : blueHi],
    listening: [glowHi, claude, orb3],
    thinking: [light ? blue : blueHi, blue, claude],
    speaking: [claude, light ? blue : blueHi, glowHi],
    ring: glowHi + '80',
  };
}

/** Animated voice orb. `levelRef.current` (0–1) is the live mic level while listening. */
export default function Orb({ mode, levelRef, theme }) {
  const canvas = useRef(null);
  const modeRef = useRef(mode);
  modeRef.current = mode;
  const colorsRef = useRef(null);
  useEffect(() => { colorsRef.current = themeColors(); }, [theme]);

  useEffect(() => {
    const ctx = canvas.current.getContext('2d');
    let t = 0, level = 0, frame;
    const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

    const blob = (c, r, amp, k, speed, phase, color, alpha) => {
      ctx.beginPath();
      for (let i = 0; i <= 120; i++) {
        const a = (i / 120) * Math.PI * 2;
        const n = Math.sin(a * k + t * speed + phase) * 0.6 + Math.sin(a * (k + 2) - t * speed * 0.7 + phase * 2) * 0.4;
        const x = c + Math.cos(a) * (r + n * amp), y = c + Math.sin(a) * (r + n * amp);
        i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
      }
      const g = ctx.createRadialGradient(c - r * 0.3, c - r * 0.3, r * 0.1, c, c, r * 1.3);
      g.addColorStop(0, color + 'FF'); g.addColorStop(0.6, color + '99'); g.addColorStop(1, color + '00');
      ctx.globalAlpha = alpha; ctx.fillStyle = g; ctx.fill();
    };

    const draw = () => {
      const m = modeRef.current, W = canvas.current.width, c = W / 2;
      t += reduced ? 0.004 : m === 'thinking' ? 0.045 : 0.018;
      let target;
      if (m === 'listening') target = levelRef.current;
      else if (m === 'speaking') target = 0.35 + Math.abs(Math.sin(t * 7)) * 0.5 * Math.abs(Math.sin(t * 1.9));
      else if (m === 'thinking') target = 0.25;
      else target = 0.06 + Math.sin(t * 1.5) * 0.03;
      level += (target - level) * 0.15;

      ctx.clearRect(0, 0, W, W);
      const COLORS = colorsRef.current || (colorsRef.current = themeColors());
      const base = 110 + level * 20, col = COLORS[m] || COLORS.idle;
      const glow = ctx.createRadialGradient(c, c, base * 0.5, c, c, base * 1.9);
      glow.addColorStop(0, col[0] + '55'); glow.addColorStop(1, col[0] + '00');
      ctx.globalAlpha = 1; ctx.fillStyle = glow; ctx.fillRect(0, 0, W, W);
      ctx.globalCompositeOperation = 'lighter';
      const amp = 8 + level * 36;
      blob(c, base, amp, 3, 1, 0, col[0], 0.9);
      blob(c, base * 0.92, amp * 1.2, 4, 1.4, 2, col[1], 0.7);
      blob(c, base * 0.8, amp * 1.4, 5, 1.9, 4, col[2], 0.55);
      ctx.globalCompositeOperation = 'source-over';
      const hl = ctx.createRadialGradient(c - base * 0.35, c - base * 0.45, 0, c - base * 0.35, c - base * 0.45, base * 0.7);
      hl.addColorStop(0, 'rgba(255,255,255,.35)'); hl.addColorStop(1, 'rgba(255,255,255,0)');
      ctx.fillStyle = hl; ctx.beginPath(); ctx.arc(c, c, base * 0.95, 0, Math.PI * 2); ctx.fill();
      if (m === 'listening') {
        ctx.strokeStyle = COLORS.ring; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.arc(c, c, base + 36 + level * 36, 0, Math.PI * 2); ctx.stroke();
      }
      frame = requestAnimationFrame(draw);
    };
    draw();
    return () => cancelAnimationFrame(frame);
  }, [levelRef]);

  return <canvas id="orb" ref={canvas} width="460" height="460" aria-hidden="true" />;
}
