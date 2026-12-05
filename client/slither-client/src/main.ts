import { Application, Graphics } from "pixi.js";
import { previous, state, receivedAt, sendAngle } from "./GameSocket";

const MAP_RADIUS = 60; // ponytail: copie de Config.map_radius, à envoyer par le serveur si ça change
const SNAKE_RADIUS = 1; // Config.radius

(async () => {
  const app = new Application();
  await app.init({ resizeTo: window, background: 0x0b0f1a, antialias: true });

  document.body.appendChild(app.canvas);

  const color = 0x4ade80;
  const g = new Graphics();
  const DURATION = 50;
  app.stage.addChild(g);

  const scale = () =>
    Math.min(app.screen.width, app.screen.height) / (2 * MAP_RADIUS);
  const toScreen = (x: number, y: number): [number, number] => [
    app.screen.width / 2 + x * scale(),
    app.screen.height / 2 + y * scale(),
  ];

  let headScreen: [number, number] = [
    app.screen.width / 2,
    app.screen.height / 2,
  ];

  app.ticker.add(() => {
    if (!state) return;
    const alpha = Math.min(1, (performance.now() - receivedAt) / DURATION);
    g.clear();
    const [X, Y] = toScreen(0, 0);
    g.circle(X, Y, state.zone_radius * scale()).stroke({
      color: 0x334155,
      width: 2,
    });

    for (let i = 0; i < state.body.length; i++) {
      if (!state.alive[i]) continue;

      const snake = state.body[i];
      const prev = previous?.body[i];

      for (let j = 0; j < snake.length; j++) {
        let [x, y] = snake[j];
        if (prev) {
          x = prev[j][0] + (x - prev[j][0]) * alpha;
          y = prev[j][1] + (y - prev[j][1]) * alpha;
        }
        const p = toScreen(x, y);
        if (i === state.slot && j === 0) headScreen = p;
        g.circle(p[0], p[1], SNAKE_RADIUS * scale()).fill(
          i === state.slot ? color : 0x60a5fa,
        );
      }
    }
  });

  const mouse = { x: 0, y: 0 };
  window.addEventListener("pointermove", (e) => {
    mouse.x = e.clientX;
    mouse.y = e.clientY;
  });

  app.ticker.add(() => {
    if (!state || state.slot === null) return;
    sendAngle(Math.atan2(mouse.y - headScreen[1], mouse.x - headScreen[0]));
  });
})();
