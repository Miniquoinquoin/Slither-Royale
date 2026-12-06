/*
 * background.js — fond animé décoratif.
 * Ce fichier est considéré comme du CSS : il ne fait que du style (aucune logique de jeu,
 * aucun appel réseau, aucune donnée utilisateur). Il n'a pas été rédigé par l'équipe :
 * il a été généré par IA, ce que le règlement autorise pour le style uniquement.
 */

// Snake geometry mirrors core/config.py (length, speed, radius, max_turn_rate).
const GAME = { length: 32, speed: 0.5, radius: 1, maxTurn: 0.12 };

const UNITS_ON_SHORT_SIDE = 120; // world units visible on the shortest screen side
const ZONE = { waitTicks: 90, shrinkTicks: 900, holdTicks: 120, minRatio: 0.2, minRadius: 4, margin: 9 };
const BOT = { lookAhead: 5, avoidDist: 3.5, edgeMargin: 8, cursorFlee: 12, wanderStep: 0.025, wanderMax: 0.06, gain: 0.6 };
const FADE_OUT = 0.035;
const FADE_IN = 0.04;
const RESPAWN_DELAY = 15; // ticks into the breath before the dead hatch again
const RELAX_GRACE = 120; // extra ticks allowed for every snake to come back
const REDUCED_MOTION_TICKS = 400;
const RESTART_RESIZE_RATIO = 0.1; // short-side change that restarts the round
const SETTLE_TICKS = 40; // collision-free ticks at the start of each round (> body length / speed)
const MAX_FRAME_MS = 200;
const MAX_DPR = 2;
const GLOW_RADIUS_PX = 140;

export const MODES = {
  full: { snakes: 16, hz: 30, relaxTicks: 75, relaxEase: "out", breathStrength: "strong", respawnEvery: 5 },
  calm: { snakes: 10, hz: 20, relaxTicks: 150, relaxEase: "inOut", breathStrength: "soft", respawnEvery: 10 },
};

const THEME_VARS = {
  palette: "--snake-palette",
  player: "--snake-player",
  scale: "--snake-scale",
  eye: "--snake-eye",
  insideCenter: "--zone-inside-center",
  inside: "--zone-inside",
  insideEdge: "--zone-inside-edge",
  outside: "--zone-outside",
  edge: "--zone-edge",
  breath: "--zone-breath",
  glow: "--cursor-glow",
  gridDot: "--grid-dot",
};

/**
 * Read every colour of the arena from the CSS custom properties.
 *
 * @param {Element} el Element whose computed style carries the theme variables.
 * @param {Window} [win] Window used for getComputedStyle.
 * @returns {object} Theme colours; `palette` is an array of colours.
 */
export function readTheme(el, win = window) {
  const css = win.getComputedStyle(el);
  const theme = {};
  for (const [key, name] of Object.entries(THEME_VARS)) theme[key] = css.getPropertyValue(name).trim();
  theme.palette = theme.palette.split(",").map((c) => c.trim()).filter(Boolean);
  return theme;
}

const EASE = {
  out: (t) => 1 - Math.pow(1 - t, 3),
  inOut: (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2),
};
const BREATH = { strong: { alpha: 0.45, width: 5 }, soft: { alpha: 0.12, width: 1 } };
const BREATH_BASE = { strong: 0.15, soft: 0.12 };

const rnd = (a, b) => a + Math.random() * (b - a);
const clamp = (x, m) => Math.max(-m, Math.min(m, x));
const wrapAngle = (x) => Math.atan2(Math.sin(x), Math.cos(x));
const dist = (ax, ay, bx, by) => Math.hypot(ax - bx, ay - by);

/**
 * Mount a canvas in `root` and run a decorative battle royale in it.
 *
 * @param {HTMLElement} root Container (#arena-bg).
 * @param {"full"|"calm"} mode Animation intensity.
 * @param {{win?: Window, now?: () => number}} [deps] Injected window / clock.
 * @returns {{stats: () => object, stop: () => void}} Handle on the running arena.
 */
export function createArena(root, mode, deps = {}) {
  const win = deps.win ?? window;
  const now = deps.now ?? (() => performance.now());
  const cfg = MODES[mode] ?? MODES.full;
  const tickMs = 1000 / cfg.hz;
  const theme = readTheme(root, win);
  const canvas = root.ownerDocument.createElement("canvas");
  root.appendChild(canvas);
  const ctx = canvas.getContext("2d");

  let W = 0, H = 0, u = 1, Wu = 0, Hu = 0;
  let zone, snakes = [], mouse = null;
  let round = 0, tick = 0, ticks = 0, phase = "play";
  let relax = null; // { from: {x, y, r}, to: zone, t: ticks elapsed, respawnDue: bool }
  let raf = 0, last = 0, acc = 0;

  function resize() {
    W = win.innerWidth;
    H = win.innerHeight;
    const dpr = Math.min(MAX_DPR, win.devicePixelRatio || 1);
    canvas.width = Math.round(W * dpr);
    canvas.height = Math.round(H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    u = Math.max(1e-3, Math.min(W, H) / UNITS_ON_SHORT_SIDE);
    Wu = W / u;
    Hu = H / u;
  }

  function makeZone(x, y) {
    const r0 = Math.max(dist(x, y, 0, 0), dist(x, y, Wu, 0), dist(x, y, 0, Hu), dist(x, y, Wu, Hu));
    const rMin = Math.max(ZONE.minRadius, ZONE.minRatio * Math.min(Wu, Hu));
    return { x, y, r: r0, r0, rMin, shrink: Math.max(0, r0 - rMin) / ZONE.shrinkTicks };
  }
  const randomCenter = () => ({ x: rnd(0.25, 0.75) * Wu, y: rnd(0.3, 0.7) * Hu });

  function makeSnake(i, x, y, a, spawning) {
    const body = Array.from({ length: GAME.length }, (_, k) => ({
      x: x - Math.cos(a) * k * GAME.speed,
      y: y - Math.sin(a) * k * GAME.speed,
    }));
    return { i, a, wander: 0, body, prev: body.map((p) => ({ ...p })), alive: true, spawning,
      fade: spawning ? 0 : 1, color: theme.palette[i % theme.palette.length] };
  }

  const solid = (s) => s.alive && !s.spawning;

  /** Free spot inside the zone, at least 12 units from every living body, or null. */
  function freeSpot() {
    for (let t = 0; t < 60; t++) {
      const ang = rnd(0, Math.PI * 2);
      const rad = Math.sqrt(Math.random()) * Math.max(2, zone.r - 14);
      const x = zone.x + Math.cos(ang) * rad, y = zone.y + Math.sin(ang) * rad;
      if (x < 12 || x > Wu - 12 || y < 12 || y > Hu - 12) continue;
      const clear = snakes.every((s) => !solid(s) || s.body.every((p, k) => k % 4 || dist(p.x, p.y, x, y) > 12));
      if (clear) return { x, y };
    }
    return null;
  }

  function newRound() {
    round++;
    tick = 0;
    phase = "play";
    const c = randomCenter();
    zone = makeZone(c.x, c.y);
    snakes = [];
    for (let i = 0; i < cfg.snakes; i++) {
      const p = freeSpot() ?? { x: rnd(0, Wu), y: rnd(0, Hu) };
      snakes.push(makeSnake(i, p.x, p.y, rnd(0, Math.PI * 2), false));
    }
  }

  function steer(s) {
    const h = s.body[0];
    s.wander = clamp(s.wander + rnd(-BOT.wanderStep, BOT.wanderStep), BOT.wanderMax);
    let turn = s.wander, want = null, urgent = false;

    // 1. avoid other bodies ahead
    const lx = h.x + Math.cos(s.a) * BOT.lookAhead, ly = h.y + Math.sin(s.a) * BOT.lookAhead;
    for (const o of snakes) {
      if (o === s || !o.alive) continue; // also steer around snakes still hatching
      const hit = o.body.find((p, k) => k % 2 === 0 && dist(p.x, p.y, lx, ly) < BOT.avoidDist);
      if (hit) {
        const cross = Math.cos(s.a) * (hit.y - h.y) - Math.sin(s.a) * (hit.x - h.x);
        turn = cross > 0 ? -GAME.maxTurn : GAME.maxTurn;
        urgent = true;
        break;
      }
    }
    // 2. stay in the zone and on screen
    const offEdge = h.x < BOT.edgeMargin || h.x > Wu - BOT.edgeMargin || h.y < BOT.edgeMargin || h.y > Hu - BOT.edgeMargin;
    if (!urgent && (dist(h.x, h.y, zone.x, zone.y) > zone.r - ZONE.margin || offEdge)) {
      want = Math.atan2(zone.y - h.y, zone.x - h.x) + s.wander * 4;
      urgent = true;
    }
    // 3. shy away from the cursor
    if (!urgent && mouse) {
      const mx = mouse.x / u, my = mouse.y / u;
      if (dist(mx, my, h.x, h.y) < BOT.cursorFlee) want = Math.atan2(my - h.y, mx - h.x) + Math.PI;
    }
    if (want !== null) turn = clamp(wrapAngle(want - s.a) * BOT.gain, GAME.maxTurn);
    s.a += clamp(turn, GAME.maxTurn);
  }

  const aliveCount = () => snakes.filter(solid).length;

  function roundOver() {
    const held = zone.r <= zone.rMin && tick > ZONE.waitTicks + ZONE.shrinkTicks + ZONE.holdTicks;
    return held || (aliveCount() <= 1 && tick > ZONE.holdTicks);
  }

  /** End of a round: the zone breathes out towards a new centre, nothing is reset. */
  function startRelax() {
    round++;
    phase = "relax";
    const c = randomCenter();
    relax = { from: { x: zone.x, y: zone.y, r: zone.r }, to: makeZone(c.x, c.y), t: 0, respawnDue: false };
  }

  function stepRelax() {
    relax.t++;
    const { from, to } = relax;
    const k = EASE[cfg.relaxEase](Math.min(1, relax.t / cfg.relaxTicks));
    zone.x = from.x + (to.x - from.x) * k;
    zone.y = from.y + (to.y - from.y) * k;
    zone.r = from.r + (to.r0 - from.r) * k;

    if (relax.t > RESPAWN_DELAY && relax.t % cfg.respawnEvery === 0) relax.respawnDue = true;
    if (relax.respawnDue) {
      const dead = snakes.find((s) => !s.alive && s.fade <= 0);
      const spot = dead && freeSpot();
      if (!dead) relax.respawnDue = false;
      else if (spot) {
        Object.assign(dead, makeSnake(dead.i, spot.x, spot.y, rnd(0, Math.PI * 2), true));
        relax.respawnDue = false;
      } // no free spot: retry next tick
    }

    const done = relax.t >= cfg.relaxTicks && snakes.every(solid); // everyone back and opaque
    if (done || relax.t >= cfg.relaxTicks + RELAX_GRACE) {
      zone = to;
      tick = 0;
      phase = "play";
      relax = null;
    }
  }

  function step() {
    tick++;
    ticks++;
    if (phase === "play") {
      if (tick > ZONE.waitTicks) zone.r = Math.max(zone.rMin, zone.r - zone.shrink);
      if (roundOver()) startRelax();
    }
    if (phase === "relax") stepRelax();

    for (const s of snakes) {
      s.prev = s.body.map((p) => ({ ...p }));
      if (!s.alive) { s.fade = Math.max(0, s.fade - FADE_OUT); continue; }
      if (s.spawning) {
        s.fade = Math.min(1, s.fade + FADE_IN);
        if (s.fade >= 1) s.spawning = false;
      }
      steer(s);
      const h = s.body[0];
      s.body.unshift({ x: h.x + Math.cos(s.a) * GAME.speed, y: h.y + Math.sin(s.a) * GAME.speed });
      s.body.pop();
    }
    // Nobody dies while the zone breathes; collisions resume a little after,
    // once snakes that crossed during the breath have slid apart.
    if (phase !== "play") return;
    const collisions = tick > SETTLE_TICKS;
    for (const s of snakes) {
      if (!solid(s)) continue;
      const h = s.body[0];
      let dead = dist(h.x, h.y, zone.x, zone.y) > zone.r;
      for (const o of snakes) {
        if (dead || !collisions) break;
        if (o !== s && solid(o)) dead = o.body.some((p) => dist(p.x, p.y, h.x, h.y) < GAME.radius * 2);
      }
      if (dead) s.alive = false;
    }
  }

  function drawZone() {
    const zx = zone.x * u, zy = zone.y * u, zr = Math.max(1, zone.r * u);
    const inside = ctx.createRadialGradient(zx, zy, 0, zx, zy, zr);
    inside.addColorStop(0, theme.insideCenter);
    inside.addColorStop(0.7, theme.inside);
    inside.addColorStop(1, theme.insideEdge);
    ctx.beginPath();
    ctx.arc(zx, zy, zr, 0, Math.PI * 2);
    ctx.fillStyle = inside;
    ctx.fill();

    ctx.beginPath();
    ctx.rect(0, 0, W, H);
    ctx.arc(zx, zy, zr, 0, Math.PI * 2, true);
    ctx.fillStyle = theme.outside;
    ctx.fill();

    ctx.beginPath();
    ctx.arc(zx, zy, zr, 0, Math.PI * 2);
    if (phase === "relax") {
      const k = 1 - Math.min(1, relax.t / cfg.relaxTicks);
      const b = BREATH[cfg.breathStrength];
      ctx.globalAlpha = BREATH_BASE[cfg.breathStrength] + b.alpha * k;
      ctx.strokeStyle = theme.breath;
      ctx.lineWidth = 1.5 + b.width * k;
    } else {
      ctx.globalAlpha = 0.18 + 0.12 * Math.sin(now() / 700);
      ctx.strokeStyle = theme.edge;
      ctx.lineWidth = 1.5;
    }
    ctx.stroke();
    ctx.globalAlpha = 1;
  }

  function drawGlow() {
    if (!mouse) return;
    const g = ctx.createRadialGradient(mouse.x, mouse.y, 0, mouse.x, mouse.y, GLOW_RADIUS_PX);
    g.addColorStop(0, theme.glow);
    g.addColorStop(1, "transparent");
    ctx.fillStyle = g;
    ctx.fillRect(mouse.x - GLOW_RADIUS_PX, mouse.y - GLOW_RADIUS_PX, GLOW_RADIUS_PX * 2, GLOW_RADIUS_PX * 2);
  }

  function drawSnake(s, alpha) {
    const r = GAME.radius * u, n = s.body.length;
    for (let i = n - 1; i >= 0; i--) {
      const p = s.prev[i], q = s.body[i];
      const x = (p.x + (q.x - p.x) * alpha) * u, y = (p.y + (q.y - p.y) * alpha) * u;
      const k = 1 - i / n;
      ctx.globalAlpha = s.fade * (0.45 + 0.5 * k);
      ctx.fillStyle = s.color;
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fill();
      if (i % 2 === 0) {
        ctx.globalAlpha = s.fade * 0.22;
        ctx.fillStyle = theme.scale;
        ctx.beginPath();
        ctx.arc(x, y, r * 0.45, 0, Math.PI * 2);
        ctx.fill();
      }
      if (i === 0) drawEyes(x, y, s.a, r, s.fade);
    }
    ctx.globalAlpha = 1;
  }

  function drawEyes(x, y, a, r, fade) {
    ctx.globalAlpha = fade * 0.85;
    ctx.fillStyle = theme.eye;
    for (const side of [-1, 1]) {
      const ex = x + Math.cos(a) * r * 0.35 + Math.cos(a + side * Math.PI / 2) * r * 0.45;
      const ey = y + Math.sin(a) * r * 0.35 + Math.sin(a + side * Math.PI / 2) * r * 0.45;
      ctx.beginPath();
      ctx.arc(ex, ey, r * 0.2, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  function draw(alpha) {
    ctx.clearRect(0, 0, W, H);
    drawZone();
    drawGlow();
    for (const s of snakes) if (s.fade > 0) drawSnake(s, alpha);
  }

  function loop(time) {
    acc += Math.min(MAX_FRAME_MS, Math.max(0, time - last));
    last = time;
    while (acc >= tickMs) { step(); acc -= tickMs; }
    draw(acc / tickMs);
    raf = win.requestAnimationFrame(loop);
  }

  const stats = () => ({ phase, alive: aliveCount(), total: cfg.snakes, round, ticks });

  // Reduced motion: one still frame of a round in progress, no loop, no cursor glow.
  if (win.matchMedia?.("(prefers-reduced-motion: reduce)").matches) {
    const still = () => {
      resize();
      newRound();
      for (let i = 0; i < REDUCED_MOTION_TICKS; i++) step();
      draw(1);
    };
    still();
    win.addEventListener("resize", still);
    return { stats, stop: () => { win.removeEventListener("resize", still); canvas.remove?.(); } };
  }

  const onMove = (e) => { mouse = { x: e.clientX, y: e.clientY }; };
  const onOut = (e) => { if (!e.relatedTarget) mouse = null; };
  // Mobile address bars resize the window while scrolling: only a real change
  // of the short side (rotation, window resize) restarts the round.
  const onResize = () => {
    const before = Math.min(W, H);
    resize();
    if (Math.abs(Math.min(W, H) - before) > RESTART_RESIZE_RATIO * before) newRound();
  };
  win.addEventListener("mousemove", onMove);
  win.addEventListener("mouseout", onOut);
  win.addEventListener("resize", onResize);

  resize();
  newRound();
  last = now();
  raf = win.requestAnimationFrame(loop);

  return {
    stats,
    stop() {
      win.cancelAnimationFrame(raf);
      win.removeEventListener("mousemove", onMove);
      win.removeEventListener("mouseout", onOut);
      win.removeEventListener("resize", onResize);
      canvas.remove?.();
    },
  };
}

if (typeof document !== "undefined") {
  const el = document.getElementById("arena-bg");
  if (el) createArena(el, el.dataset.mode === "calm" ? "calm" : "full");
}
