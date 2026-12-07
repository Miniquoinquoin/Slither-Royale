import { Application, Color, Graphics } from "pixi.js";
import { previous, state, receivedAt, sendAngle } from "./GameSocket";
import { drawZoneFill } from "./zone";

const SNAKE_RADIUS = 1; // Config.radius
const VIEW_RADIUS = 18;
const MAP_RADIUS = 60; // Config.map_radius
const GRID_STEP = 4;

// Colours come from the CSS theme (theme.css :root), the single source of truth.
const readTheme = () => {
  const css = getComputedStyle(document.documentElement);
  const v = (name: string) => css.getPropertyValue(name).trim();
  return {
    background: v("--bg-center"),
    player: v("--snake-player"),
    palette: v("--snake-palette")
      .split(",")
      .map((c) => c.trim())
      .filter(Boolean),
    scale: v("--snake-scale"),
    eye: v("--snake-eye"),
    inside: v("--zone-inside"),
    outside: v("--zone-outside"),
    edge: v("--zone-edge"),
    mapEdge: v("--cream"),
    gridDot: v("--grid-dot"),
  };
};

// Pixi fill/stroke style from a CSS colour, keeping its own alpha.
const paint = (css: string, alpha = 1) => {
  const c = new Color(css);
  return { color: c.toNumber(), alpha: c.alpha * alpha };
};

let finished = false;

function showGameOver(s: NonNullable<typeof state>) {
  finished = true;
  const winner = s.winner;
  const banner = document.createElement("div");
  banner.className = "game-over";
  const title = document.createElement("h1");
  title.className = "game-over__title";
  if (s.slot !== null && s.alive[s.slot]) {
    title.textContent = "Victoire !";
  } else if (winner === null) {
    title.textContent = "Egalité !";
  } else {
    title.textContent = `Joueur ${s.winner} a gagné !`;
  }
  banner.appendChild(title);
  document.body.appendChild(banner);
  setTimeout(() => (location.href = "/"), 3000);
}

(async () => {
  const theme = readTheme();
  const app = new Application();
  await app.init({
    resizeTo: window,
    background: theme.background,
    antialias: true,
  });

  document.body.appendChild(app.canvas);

  const g = new Graphics();
  const DURATION = 50;
  app.stage.addChild(g);

  const scale = () =>
    Math.min(app.screen.width, app.screen.height) / (2 * VIEW_RADIUS);
  const toScreen = (x: number, y: number): [number, number] => [
    app.screen.width / 2 + (x - camera.x) * scale(),
    app.screen.height / 2 + (y - camera.y) * scale(),
  ];

  const lerp = (start: number, end: number, t: number): number =>
    start + (end - start) * t;

  const getSegmentPos = (
    snakeId: number,
    segId: number,
    alpha: number,
  ): [number, number] => {
    const [currX, currY] = state!.body[snakeId][segId];

    if (previous) {
      const [prevX, prevY] = previous.body[snakeId][segId];
      return [lerp(prevX, currX, alpha), lerp(prevY, currY, alpha)];
    } else {
      return [currX, currY];
    }
  };

  const camera = { x: 0, y: 0 };

  app.ticker.add(() => {
    if (!state) return;

    if (state.over && !finished) {
      showGameOver(state);
    }

    const alpha = Math.min(1, (performance.now() - receivedAt) / DURATION);
    g.clear();

    if (state.slot !== null && state.alive[state.slot]) {
      const [x, y] = getSegmentPos(state.slot, 0, alpha);
      camera.x = x;
      camera.y = y;
    }

    const [X, Y] = toScreen(0, 0);
    const k = scale();
    const zoneR = state.zone_radius * k;
    const { width: W, height: H } = app.screen;

    // Zone: green arena inside, rust outside, soft edge (grid drawn on top).
    drawZoneFill(
      g,
      X,
      Y,
      zoneR,
      W,
      H,
      paint(theme.inside),
      paint(theme.outside),
    );

    // Grid dots inside the map, so the camera motion is readable.
    const halfW = W / 2 / k + GRID_STEP;
    const halfH = H / 2 / k + GRID_STEP;
    const x0 = Math.floor((camera.x - halfW) / GRID_STEP) * GRID_STEP;
    const y0 = Math.floor((camera.y - halfH) / GRID_STEP) * GRID_STEP;
    for (let gx = x0; gx < camera.x + halfW; gx += GRID_STEP) {
      for (let gy = y0; gy < camera.y + halfH; gy += GRID_STEP) {
        if (Math.hypot(gx, gy) > MAP_RADIUS) continue;
        const [sx, sy] = toScreen(gx, gy);
        g.rect(sx - 1, sy - 1, 2, 2);
      }
    }
    g.fill(paint(theme.gridDot));

    g.circle(X, Y, zoneR).stroke({ ...paint(theme.edge, 0.3), width: 1.5 });
    g.circle(X, Y, MAP_RADIUS * k).stroke({
      ...paint(theme.mapEdge, 0.35),
      width: 2,
    });

    const r = SNAKE_RADIUS * k;
    for (let i = 0; i < state.body.length; i++) {
      if (!state.alive[i]) continue;

      const snake = state.body[i];
      const prev = previous?.body[i];
      const body =
        i === state.slot
          ? theme.player
          : theme.palette[i % theme.palette.length];

      // Tail first so the head is drawn on top.
      for (let j = snake.length - 1; j >= 0; j--) {
        let [x, y] = snake[j];
        if (prev) {
          x = prev[j][0] + (x - prev[j][0]) * alpha;
          y = prev[j][1] + (y - prev[j][1]) * alpha;
        }
        const p = toScreen(x, y);
        const fade = 1 - j / snake.length;
        g.circle(p[0], p[1], r).fill(paint(body, 0.45 + 0.5 * fade));
        if (j % 2 === 0) {
          g.circle(p[0], p[1], r * 0.45).fill(paint(theme.scale, 0.22));
        }
        if (j === 0) {
          const a = state.angle[i];
          for (const side of [-1, 1]) {
            const ex =
              p[0] +
              Math.cos(a) * r * 0.35 +
              Math.cos(a + (side * Math.PI) / 2) * r * 0.45;
            const ey =
              p[1] +
              Math.sin(a) * r * 0.35 +
              Math.sin(a + (side * Math.PI) / 2) * r * 0.45;
            g.circle(ex, ey, r * 0.2).fill(paint(theme.eye, 0.85));
          }
        }
      }
    }
  });

  const mouse = { x: 0, y: 0 };
  window.addEventListener("pointermove", (e) => {
    mouse.x = e.clientX;
    mouse.y = e.clientY;
  });

  // The camera is centered on the player's head, so aim from the screen center.
  app.ticker.add(() => {
    if (!state || state.slot === null) return;
    sendAngle(
      Math.atan2(
        mouse.y - app.screen.height / 2,
        mouse.x - app.screen.width / 2,
      ),
    );
  });
})();
