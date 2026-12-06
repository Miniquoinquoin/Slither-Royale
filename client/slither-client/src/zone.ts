import type { Graphics } from "pixi.js";

type Paint = { color: number; alpha: number };

/**
 * Fill the zone: `inside` within the circle, `outside` everywhere else on screen.
 *
 * Pixi's `cut()` only works when the hole lies fully inside the shape, so the
 * outside is a concentric circle reaching the farthest screen corner, not the
 * screen rectangle (which the zone overflows for most of a match).
 */
export function drawZoneFill(
  g: Graphics,
  x: number,
  y: number,
  r: number,
  w: number,
  h: number,
  inside: Paint,
  outside: Paint,
): void {
  g.circle(x, y, r).fill(inside);
  const far = Math.max(
    Math.hypot(x, y),
    Math.hypot(w - x, y),
    Math.hypot(x, h - y),
    Math.hypot(w - x, h - y),
  );
  if (far > r) {
    g.circle(x, y, far + 2).fill(outside);
    g.circle(x, y, r).cut();
  }
}
