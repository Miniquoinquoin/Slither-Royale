type GameState = {
  tick: number;
  body: number[][][];
  angle: number[];
  alive: boolean[];
  kills: number[];
  death_tick: number[];
  killer: number[];
  zone_radius: number;
};

// export let state: GameState | null = null;

export let previous: GameState | null = null;
export let state: GameState | null = null;
export let receivedAt = 0;

const ws = new WebSocket("ws://localhost:8765");

ws.onopen = () => console.log("[ws] connecté");
ws.onclose = () => console.log("[ws] fermé");
ws.onmessage = (event) => {
  // update(state!);
  previous = state;
  state = JSON.parse(event.data);
  receivedAt = performance.now();
};

export function sendAngle(angle: number) {
  if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ angle }));
}

// function update(s: GameState) {
//     console.log(s.t, s.snakes.length);
//     console.log(s);
// }
