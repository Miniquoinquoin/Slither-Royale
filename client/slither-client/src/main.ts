import { Application, Graphics } from "pixi.js";
// import { state } from './GameSocket';
import { previous, state, receivedAt, sendAngle} from "./GameSocket";

(async () => {
  const app = new Application();
  await app.init({ resizeTo: window, background: 0x0b0f1a, antialias: true });

  document.body.appendChild(app.canvas);

  const color = 0x4ade80;
  const g = new Graphics();
  const DURATION = 50;
  app.stage.addChild(g);

  app.ticker.add(() => {
    if (!state) return;
    const alpha = Math.min(1, (performance.now() - receivedAt) / DURATION);
    console.log(alpha);
    g.clear();
    // for (const snake of state.snakes) {
    //   for (let i = snake.pts.length - 2; i >= 0; i -= 2) {
    //     g.circle(snake.pts[i], snake.pts[i + 1], snake.r).fill(color);
    //   }
    // }

    for (let i = 0; i < state.body.length; i++) {
      if (!state.alive[i]) continue;

      const snake = state.body[i];
      const prev = previous?.body[i];

      for (let j = 0; j < snake.length - 1; j++) {
        let [x, y] = snake[j];
        if (prev) {
          x = prev[j][0] + (x - prev[j][0]) * alpha;
          y = prev[j][1] + (y - prev[j][1]) * alpha;
        }
        g.circle(x, y, 14).fill(color);
      }
    }
  });

  const head = new Graphics().circle(0, 0, 20).fill(0x4ade80);
  head.position.set(app.screen.width / 2, app.screen.height / 2);

  app.stage.addChild(head);

  const mouse = { x: head.x, y: head.y };
  window.addEventListener("pointermove", (e) => {
    mouse.x = e.clientX;
    mouse.y = e.clientY;
  });

  const SPEED = 200;
  app.ticker.add((ticker) => {
    const dt = ticker.deltaMS / 1000;
    const angle = Math.atan2(mouse.y - head.y, mouse.x - head.x);

    head.x += Math.cos(angle) * SPEED * dt;
    head.y += Math.sin(angle) * SPEED * dt;

    sendAngle(angle);
  });
})();
