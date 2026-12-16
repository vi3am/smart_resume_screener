import { useEffect, useRef } from "react";

const LEVELS = [0, 0.26, 0.52, 0.78, 1];
const LOOP_SEC = 20;
const TAU = Math.PI * 2;

function clamp(v, min, max) {
  return v < min ? min : v > max ? max : v;
}

function smoothstep(edge0, edge1, x) {
  const t = clamp((x - edge0) / (edge1 - edge0), 0, 1);
  return t * t * (3 - 2 * t);
}

function fract(x) {
  return x - Math.floor(x);
}

function hash2d(x, y) {
  return fract(Math.sin(x * 127.1 + y * 311.7) * 43758.5453123);
}

function quantizeLevel(ink) {
  if (ink <= 0.14) return 0;
  let best = LEVELS[1];
  let bestDist = Infinity;
  for (let i = 1; i < LEVELS.length; i += 1) {
    const d = Math.abs(ink - LEVELS[i]);
    if (d < bestDist) {
      bestDist = d;
      best = LEVELS[i];
    }
  }
  return best;
}

export default function DotMatrixBackdrop({ className = "" }) {
  const canvasRef = useRef(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;

    const ctx = canvas.getContext("2d");
    if (!ctx) return undefined;

    const reduceMotionQuery =
      typeof window.matchMedia === "function"
        ? window.matchMedia("(prefers-reduced-motion: reduce)")
        : null;

    let destroyed = false;
    let rafId = 0;
    let W = 1280;
    let H = 720;
    let step = 7;
    let rowStep = 14.35;
    let R = 3.08;
    let cols = 185;
    let rows = 52;

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      W = canvas.clientWidth || window.innerWidth || 1280;
      H = canvas.clientHeight || window.innerHeight || 720;

      canvas.width = Math.max(1, Math.round(W * dpr));
      canvas.height = Math.max(1, Math.round(H * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      step = Math.max(6, W / 170);
      rowStep = step * 2.05;
      R = step * 0.44;
      cols = Math.max(2, Math.ceil(W / step) + 2);
      rows = Math.max(2, Math.ceil(H / rowStep) + 2);
    };

    const render = (nowMs) => {
      if (destroyed) return;

      const sec = ((nowMs / 1000) % LOOP_SEC + LOOP_SEC) % LOOP_SEC;
      const ph = (sec / LOOP_SEC) * TAU;
      const gTick = Math.floor(sec * 7);

      ctx.fillStyle = "#f8fafc";
      ctx.fillRect(0, 0, W, H);

      ctx.fillStyle = "rgba(15, 23, 42, 0.58)";
      ctx.beginPath();

      const halfW = W * 0.5;
      const halfH = H * 0.5;
      const qRadiusX = Math.max(210, W * 0.21);
      const qRadiusY = Math.max(200, H * 0.29);

      for (let r = 0; r < rows; r += 1) {
        const y = r * rowStep;
        const ny = y / H;
        if (ny < 0.08 || ny > 0.94) continue;

        const verticalFade =
          smoothstep(0.08, 0.20, ny) * (1 - smoothstep(0.82, 0.93, ny));
        const rowRand = hash2d(r, gTick);
        const glitchActive = rowRand > 0.955;
        const rowShiftX = glitchActive
          ? (hash2d(r + 13, gTick) - 0.5) * 0.06
          : 0;

        for (let c = 0; c < cols; c += 1) {
          const x = c * step;
          const nx = x / W + rowShiftX;

          // Symmetrical calm reach envelopes along left and right flanks
          const sideDist = Math.abs(nx - 0.5) * 2;
          const wingMask =
            smoothstep(0.18, 0.58, sideDist) * (1 - smoothstep(0.92, 1.04, sideDist) * 0.35);

          const waveY1 =
            0.53 +
            Math.sin(nx * 5.2 + ph) * 0.13 +
            Math.cos(nx * 3.1 - ph * 2) * 0.07;
          const waveY2 =
            0.49 -
            Math.sin(nx * 4.4 - ph) * 0.11 +
            Math.cos(nx * 2.6 + ph) * 0.06;

          const d1 = (ny - waveY1) / 0.23;
          const d2 = (ny - waveY2) / 0.17;
          const ridge1 = Math.exp(-(d1 * d1));
          const ridge2 = Math.exp(-(d2 * d2)) * 0.62;
          const field = Math.min(1, ridge1 + ridge2);

          // Center quiet-zone fade keeps floating content crisp and readable
          const qDist = Math.hypot((x - halfW) / qRadiusX, (y - halfH) / qRadiusY);
          const quietFade = smoothstep(0.60, 1.35, qDist);

          let ink = field * wingMask * verticalFade * (0.14 + 0.86 * quietFade) * 0.72;

          if (glitchActive && hash2d(c, r + gTick) > 0.88) {
            ink += 0.22 * wingMask * quietFade;
          }

          const q = quantizeLevel(ink);
          if (q <= 0) continue;

          const radius = q === LEVELS[1] ? R * 0.36 : R * Math.sqrt(q) * 0.86;
          ctx.moveTo(x + radius, y);
          ctx.arc(x, y, radius, 0, TAU);
        }
      }

      ctx.fill();
    };

    const tick = (now) => {
      if (destroyed) return;
      render(now);
      rafId = window.requestAnimationFrame(tick);
    };

    const startPlayback = () => {
      if (destroyed) return;
      window.cancelAnimationFrame(rafId);
      if (typeof document !== "undefined" && document.hidden) {
        return;
      }
      if (reduceMotionQuery && reduceMotionQuery.matches) {
        render(0);
      } else {
        rafId = window.requestAnimationFrame(tick);
      }
    };

    resize();
    startPlayback();

    const handleResize = () => {
      resize();
      if (reduceMotionQuery && reduceMotionQuery.matches) {
        render(0);
      }
    };

    const handleMotionChange = () => {
      startPlayback();
    };

    const handleVisibilityChange = () => {
      startPlayback();
    };

    window.addEventListener("resize", handleResize);
    if (typeof document !== "undefined") {
      document.addEventListener("visibilitychange", handleVisibilityChange);
    }
    if (reduceMotionQuery) {
      if (typeof reduceMotionQuery.addEventListener === "function") {
        reduceMotionQuery.addEventListener("change", handleMotionChange);
      } else if (typeof reduceMotionQuery.addListener === "function") {
        reduceMotionQuery.addListener(handleMotionChange);
      }
    }

    return () => {
      destroyed = true;
      window.cancelAnimationFrame(rafId);
      window.removeEventListener("resize", handleResize);
      if (typeof document !== "undefined") {
        document.removeEventListener("visibilitychange", handleVisibilityChange);
      }
      if (reduceMotionQuery) {
        if (typeof reduceMotionQuery.removeEventListener === "function") {
          reduceMotionQuery.removeEventListener("change", handleMotionChange);
        } else if (typeof reduceMotionQuery.removeListener === "function") {
          reduceMotionQuery.removeListener(handleMotionChange);
        }
      }
    };
  }, []);

  return (
    <canvas
      ref={canvasRef}
      aria-hidden="true"
      className={`pointer-events-none fixed inset-0 h-full w-full block ${className}`.trim()}
    />
  );
}
