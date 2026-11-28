import { useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../hooks/useAuth.js";
import { useOrganization } from "../hooks/useOrganization.js";
import "../styles/landingHero.css";

const HAND_SHEET_URL =
  "https://images.higgs.ai/?default=1&output=webp&url=https%3A%2F%2Fd8j0ntlcm91z4.cloudfront.net%2Fuser_38xzZboKViGWJOttwIXH07lWA1P%2Fhf_20261030_025250_100df7b8-31fd-4614-aa4a-c1b7d5b6b273.png&w=1600&q=85";

const ORIG_SHEET_W = 2688;
const ORIG_SHEET_H = 1520;
const HAND_RECTS = {
  LA: [0, 0.06, 0.47, 0.40],
  RA: [0.53, 0.06, 0.47, 0.40],
  LB: [0, 0.55, 0.47, 0.40],
  RB: [0.53, 0.55, 0.47, 0.40],
};

const TILE_W = 420;
const HAND_ASPECT = (0.40 * ORIG_SHEET_H) / (0.47 * ORIG_SHEET_W);
const LEVELS = [0, 0.26, 0.52, 0.78, 1];
const LOOP_SEC = 20;
const TAU = Math.PI * 2;

const CAPABILITY_LOGOS = [
  {
    label: "Hybrid v2",
    d: "M3 15c0-7 5-12 14-12-1 9-6 14-13 13l-1 2-2-1z",
  },
  {
    label: "MiniLM-L6",
    d: "M10 1l8 4.5v9L10 19l-8-4.5v-9zM10 6l-4 2.3v4.4L10 15l4-2.3V8.3z",
  },
  {
    label: "spaCy NLP",
    d: "M1 5q4.5-3 9 0t9 0v3q-4.5 3-9 0t-9 0zm0 7q4.5-3 9 0t9 0v3q-4.5 3-9 0t-9 0z",
  },
  {
    label: "Redis RQ",
    d: "M10 1a9 9 0 110 18 9 9 0 010-18zm0 3a6 6 0 100 12 6 6 0 000-12zm0 3a3 3 0 110 6 3 3 0 010-6z",
  },
  {
    label: "Multi-Org",
    d: "M1 17L7 6l3 5 3-7 6 13z",
  },
  {
    label: "CSV Export",
    d: "M10 1l9 4-9 4-9-4zm-9 8l9 4 9-4v3l-9 4-9-4zm0 5l9 4 9-4v2l-9 4-9-4z",
  },
];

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

function mixAt(sec) {
  const pR =
    smoothstep(2.4, 3.6, sec) * (1 - smoothstep(9.2, 10.4, sec));
  const pL =
    smoothstep(6.2, 7.4, sec) * (1 - smoothstep(13.4, 14.6, sec));
  return {
    pR,
    pL,
    fR: 4 * pR * (1 - pR),
    fL: 4 * pL * (1 - pL),
  };
}

function drawCapsule(ctx, x1, y1, x2, y2, rStart, rEnd) {
  const dx = x2 - x1;
  const dy = y2 - y1;
  const len = Math.hypot(dx, dy) || 1;
  const steps = Math.max(4, Math.ceil(len / 4));
  for (let i = 0; i <= steps; i += 1) {
    const t = i / steps;
    const x = x1 + dx * t;
    const y = y1 + dy * t;
    const r = rStart + (rEnd - rStart) * t;
    ctx.beginPath();
    ctx.arc(x, y, r, 0, TAU);
    ctx.fill();
  }
}

function createProceduralHandTile(key, width, height) {
  const tile = document.createElement("canvas");
  tile.width = width;
  tile.height = height;
  const ctx = tile.getContext("2d");
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, width, height);

  const isRight = key[0] === "R";
  const isOpen = key[1] === "B";

  ctx.save();
  if (isRight) {
    ctx.translate(width, 0);
    ctx.scale(-1, 1);
  }

  // Forearm & wrist grayscale shading so offline fallback renders full halftone relief.
  const grad = ctx.createLinearGradient(0, height * 0.35, width * 0.92, height * 0.55);
  grad.addColorStop(0, "#101010");
  grad.addColorStop(0.55, "#262626");
  grad.addColorStop(1, "#444444");
  ctx.fillStyle = grad;

  drawCapsule(ctx, -width * 0.05, height * 0.64, width * 0.44, height * 0.52, height * 0.14, height * 0.11);
  // Palm massif
  drawCapsule(ctx, width * 0.40, height * 0.50, width * 0.63, height * 0.48, height * 0.11, height * 0.10);

  if (isOpen) {
    // Open palm with spread reaching fingers
    drawCapsule(ctx, width * 0.54, height * 0.44, width * 0.72, height * 0.25, height * 0.045, height * 0.028);
    drawCapsule(ctx, width * 0.61, height * 0.44, width * 0.87, height * 0.31, height * 0.042, height * 0.025);
    drawCapsule(ctx, width * 0.63, height * 0.49, width * 0.93, height * 0.46, height * 0.042, height * 0.024);
    drawCapsule(ctx, width * 0.61, height * 0.54, width * 0.88, height * 0.60, height * 0.038, height * 0.022);
    drawCapsule(ctx, width * 0.56, height * 0.57, width * 0.78, height * 0.71, height * 0.034, height * 0.020);
  } else {
    // Creation-of-Adam pointing pose
    drawCapsule(ctx, width * 0.55, height * 0.42, width * 0.73, height * 0.33, height * 0.042, height * 0.026);
    drawCapsule(ctx, width * 0.62, height * 0.45, width * 0.95, height * 0.46, height * 0.040, height * 0.022);
    drawCapsule(ctx, width * 0.60, height * 0.52, width * 0.78, height * 0.66, height * 0.040, height * 0.028);
    drawCapsule(ctx, width * 0.56, height * 0.56, width * 0.70, height * 0.72, height * 0.036, height * 0.026);
  }

  // Highlight ridge on upper forearm for tonal halftone gradation
  ctx.fillStyle = "rgba(255, 255, 255, 0.28)";
  drawCapsule(ctx, width * 0.02, height * 0.54, width * 0.52, height * 0.45, height * 0.032, height * 0.024);

  ctx.restore();
  return tile;
}

function buildFallbackTiles() {
  const tileH = Math.round(TILE_W * HAND_ASPECT);
  return {
    LA: createProceduralHandTile("LA", TILE_W, tileH),
    RA: createProceduralHandTile("RA", TILE_W, tileH),
    LB: createProceduralHandTile("LB", TILE_W, tileH),
    RB: createProceduralHandTile("RB", TILE_W, tileH),
  };
}

function sliceSheetTiles(img) {
  const iw = img.naturalWidth || ORIG_SHEET_W;
  const ih = img.naturalHeight || ORIG_SHEET_H;
  const out = {};

  for (const [key, [rx, ry, rw, rh]] of Object.entries(HAND_RECTS)) {
    const sx = rx * iw;
    const sy = ry * ih;
    const sw = rw * iw;
    const sh = rh * ih;
    const th = Math.max(1, Math.round(TILE_W * (sh / sw)));

    const tile = document.createElement("canvas");
    tile.width = TILE_W;
    tile.height = th;
    const tCtx = tile.getContext("2d", { willReadFrequently: true });
    tCtx.fillStyle = "#ffffff";
    tCtx.fillRect(0, 0, TILE_W, th);
    tCtx.drawImage(img, sx, sy, sw, sh, 0, 0, TILE_W, th);

    // Probe pixel read to confirm CORS proxy permitted readback cleanly.
    tCtx.getImageData(0, 0, 1, 1);
    out[key] = tile;
  }

  return out;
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

export default function LandingPage() {
  const canvasRef = useRef(null);
  const { isAuthenticated } = useAuth();
  const { activeOrganization, hasOrganizations } = useOrganization();

  const workspaceDestination = isAuthenticated
    ? activeOrganization
      ? "/workspace"
      : hasOrganizations
        ? "/select-organization"
        : "/onboarding"
    : "/login";

  useEffect(() => {
    document.title = "Smart Resume Screener — Auditable Candidate Screening";
  }, []);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return undefined;

    const ctx = canvas.getContext("2d");
    if (!ctx) return undefined;

    const reduceMotionQuery =
      typeof window.matchMedia === "function"
        ? window.matchMedia("(prefers-reduced-motion: reduce)")
        : null;

    let tiles = buildFallbackTiles();
    let destroyed = false;
    let rafId = 0;

    // Viewport & halftone field state
    let W = 1280;
    let H = 720;
    let step = 6;
    let rowStep = 12.3;
    let R = 2.76;
    let portrait = false;
    let cols = 220;
    let rows = 62;
    let seeds = new Float32Array(0);

    const fA = document.createElement("canvas");
    const fB = document.createElement("canvas");
    const fACtx = fA.getContext("2d", { willReadFrequently: true });
    const fBCtx = fB.getContext("2d", { willReadFrequently: true });

    const resize = () => {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      W = canvas.clientWidth || window.innerWidth || 1280;
      H = canvas.clientHeight || window.innerHeight || 720;

      canvas.width = Math.max(1, Math.round(W * dpr));
      canvas.height = Math.max(1, Math.round(H * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      portrait = H > W * 1.05;
      step = Math.max(5, W / 205);
      rowStep = step * 2.05;
      R = step * 0.46;

      cols = Math.max(2, Math.ceil(W / step) + 2);
      rows = Math.max(2, Math.ceil(H / rowStep) + 2);

      fA.width = cols;
      fA.height = rows;
      fB.width = cols;
      fB.height = rows;

      seeds = new Float32Array(cols * rows);
      for (let r = 0; r < rows; r += 1) {
        for (let c = 0; c < cols; c += 1) {
          seeds[r * cols + c] = hash2d(c, r);
        }
      }
    };

    const drawPair = (fieldCtx, leftTile, rightTile, motion) => {
      if (!fieldCtx || !leftTile || !rightTile) return;
      fieldCtx.save();
      fieldCtx.setTransform(1, 0, 0, 1, 0, 0);
      fieldCtx.fillStyle = "#ffffff";
      fieldCtx.fillRect(0, 0, cols, rows);

      fieldCtx.scale(cols / W, rows / H);

      const { hw, hh, lx, ly, rx, ry, rollL, rollR, scL, scR } = motion;

      // Left hand (enters from left margin)
      fieldCtx.save();
      fieldCtx.translate(lx + hw * 0.2, ly + hh * 0.5);
      fieldCtx.rotate(rollL);
      fieldCtx.scale(scL, scL);
      fieldCtx.drawImage(leftTile, -hw * 0.2, -hh * 0.5, hw, hh);
      fieldCtx.restore();

      // Right hand (enters from right margin)
      fieldCtx.save();
      fieldCtx.translate(rx + hw * 0.8, ry + hh * 0.5);
      fieldCtx.rotate(rollR);
      fieldCtx.scale(scR, scR);
      fieldCtx.drawImage(rightTile, -hw * 0.8, -hh * 0.5, hw, hh);
      fieldCtx.restore();

      fieldCtx.restore();
    };

    const render = (nowMs) => {
      if (destroyed || !fACtx || !fBCtx) return;

      const sec = ((nowMs / 1000) % LOOP_SEC + LOOP_SEC) % LOOP_SEC;
      const ph = (sec / LOOP_SEC) * TAU;
      const { pR, pL, fR, fL } = mixAt(sec);

      const hw = portrait ? W * 0.68 : Math.min(W * 0.46, H * 0.80);
      const hh = hw * HAND_ASPECT;
      const cy = portrait ? H * 0.60 : H * 0.59;
      const gap = portrait ? W * 0.01 : W * 0.015;

      const motion = {
        hw,
        hh,
        lx: W * 0.5 - gap - hw + Math.sin(ph) * (W * 0.014),
        ly: cy - hh * 0.5 + Math.cos(ph * 2) * (H * 0.010),
        rx: W * 0.5 + gap - Math.sin(ph) * (W * 0.014),
        ry: cy - hh * 0.5 - Math.cos(ph * 2) * (H * 0.010),
        rollL: Math.sin(ph + 0.6) * 0.028,
        rollR: Math.sin(ph + 3.7) * 0.028,
        scL: 1 + Math.sin(ph) * 0.018,
        scR: 1 + Math.sin(ph + Math.PI) * 0.018,
      };

      drawPair(fACtx, tiles.LA, tiles.RA, motion);
      drawPair(fBCtx, tiles.LB, tiles.RB, motion);

      let aData;
      let bData;
      try {
        aData = fACtx.getImageData(0, 0, cols, rows).data;
        bData = fBCtx.getImageData(0, 0, cols, rows).data;
      } catch {
        tiles = buildFallbackTiles();
        drawPair(fACtx, tiles.LA, tiles.RA, motion);
        drawPair(fBCtx, tiles.LB, tiles.RB, motion);
        aData = fACtx.getImageData(0, 0, cols, rows).data;
        bData = fBCtx.getImageData(0, 0, cols, rows).data;
      }

      ctx.fillStyle = "#f7f7f5";
      ctx.fillRect(0, 0, W, H);

      ctx.fillStyle = "#0d0d0d";
      ctx.beginPath();

      const gTick = Math.floor(sec * 7);
      const halfW = W * 0.5;
      const copyMidY = H * 0.36;

      for (let r = 0; r < rows; r += 1) {
        const y = r * rowStep;
        if (y < H * 0.14 || y > H * 0.94) continue;

        const rowRand = hash2d(r, gTick);
        const glitchActive = rowRand > 0.945;
        const shiftCols = glitchActive
          ? Math.round((hash2d(r + 17, gTick) - 0.5) * 4)
          : 0;

        for (let c = 0; c < cols; c += 1) {
          const x = c * step;
          const onRight = x >= halfW;
          const p = onRight ? pR : pL;
          const front = onRight ? fR : fL;
          const seed = seeds[r * cols + c];

          const srcCol = clamp(c + shiftCols, 0, cols - 1);
          const idx = (r * cols + srcCol) * 4;
          const data = p > seed ? bData : aData;

          const lum = (data[idx] + data[idx + 1] + data[idx + 2]) / 765;
          let ink = 1 - lum;

          if (front > 0.06 && Math.abs(p - seed) < 0.16) {
            ink += (hash2d(c + gTick, r) - 0.36) * 0.30 * front;
          }

          if (glitchActive && hash2d(c, r + gTick) > 0.92) {
            ink += 0.25;
          }

          // Quiet-zone fade behind headline & bottom capability strip
          const dxCopy = (x - halfW) / (W * 0.26);
          const dyCopy = (y - copyMidY) / (H * 0.17);
          const copyDist = Math.hypot(dxCopy, dyCopy);
          const copyFade = smoothstep(0.55, 1.35, copyDist);
          const bottomFade = 1 - smoothstep(H * 0.84, H * 0.93, y) * 0.72;
          const topFade = smoothstep(H * 0.14, H * 0.26, y);

          ink *= (0.18 + 0.82 * copyFade) * bottomFade * topFade;

          const q = quantizeLevel(ink);
          if (q <= 0) continue;

          const radius = q === LEVELS[1] ? R * 0.38 : R * Math.sqrt(q);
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

    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => {
      if (destroyed) return;
      try {
        tiles = sliceSheetTiles(img);
        if (reduceMotionQuery && reduceMotionQuery.matches) {
          render(0);
        }
      } catch {
        tiles = buildFallbackTiles();
      }
    };
    img.onerror = () => {
      if (destroyed) return;
      tiles = buildFallbackTiles();
    };
    img.src = HAND_SHEET_URL;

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
    <section className="kd-hero" aria-label="Smart Resume Screener overview">
      <canvas ref={canvasRef} className="kd-dots" aria-hidden="true" />

      <header>
        <nav className="kd-nav" aria-label="Primary navigation">
          <Link className="kd-brand" to="/home">
            <svg
              width="16"
              height="18"
              viewBox="0 0 16 18"
              fill="currentColor"
              aria-hidden="true"
            >
              <path d="M1 2h14v2.6H1zm0 5.7h10v2.6H1zm0 5.7h14v2.6H1z" />
            </svg>
            <span>Screener</span>
          </Link>

          <Link className="kd-nav-link" to="/workspace">
            Screening
          </Link>
          <Link className="kd-nav-link" to="/jobs">
            Jobs
          </Link>
          <Link className="kd-nav-link kd-nav-link--hide-sm" to="/invitations/accept">
            Invitations
          </Link>
          <Link className="kd-nav-link kd-nav-link--hide-sm" to="/register">
            Register
          </Link>

          <Link className="kd-signin" to={workspaceDestination}>
            {isAuthenticated ? "Workspace" : "Sign In"}
          </Link>
        </nav>
      </header>

      <main className="kd-copy">
        <h1 className="kd-h1">
          <span className="kd-h1-mute">Connecting</span>
          Human Talent.
        </h1>
        <p className="kd-sub">
          We&rsquo;re not replacing hiring judgment. We&rsquo;re building a
          clearer way to screen talent.
        </p>

        <div className="kd-cta">
          <Link
            className="kd-cta-btn"
            to={isAuthenticated ? workspaceDestination : "/register"}
          >
            {isAuthenticated ? "Open Workspace" : "Start Screening"}
          </Link>
        </div>
      </main>

      <footer className="kd-logos" aria-label="Core platform capabilities">
        {CAPABILITY_LOGOS.map((item) => (
          <span className="kd-logo-item" key={item.label}>
            <svg
              width="16"
              height="16"
              viewBox="0 0 20 20"
              fill="currentColor"
              aria-hidden="true"
            >
              <path d={item.d} />
            </svg>
            <span>{item.label}</span>
          </span>
        ))}
      </footer>
    </section>
  );
}
