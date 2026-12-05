type GameState = {
  tick: number;
  body: number[][][];
  angle: number[];
  alive: boolean[];
  kills: number[];
  death_tick: number[];
  killer: number[];
  zone_radius: number;
  slot: number | null;
  over: boolean;
  winner: string | null;
};

export let previous: GameState | null = null;
export let state: GameState | null = null;
export let receivedAt = 0;

const proto = location.protocol === "https:" ? "wss" : "ws";
const ws = new WebSocket(`${proto}://${location.host}/ws/game/`);

ws.onopen = () => console.log("[ws] connecté");
ws.onclose = () => (location.href = "/");
ws.onmessage = (event) => {
  previous = state;
  state = JSON.parse(event.data);
  receivedAt = performance.now();
};

export function sendAngle(angle: number) {
  if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ angle }));
}
