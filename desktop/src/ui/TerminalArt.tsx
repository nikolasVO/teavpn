/** Local, static vector artwork: no downloads, animation loop or canvas tracking. */
type Point = readonly [number, number];
const continents: readonly (readonly Point[])[] = [
  [[-168, 70], [-145, 72], [-125, 60], [-110, 54], [-85, 55], [-60, 48], [-53, 25], [-81, 8], [-102, 19], [-116, 32], [-128, 48], [-155, 57]],
  [[-80, 10], [-65, 9], [-48, -2], [-35, -9], [-43, -25], [-54, -39], [-68, -55], [-76, -39], [-73, -14]],
  [[-54, 59], [-43, 60], [-18, 77], [-30, 83], [-56, 78]],
  [[-18, 35], [4, 37], [25, 32], [43, 12], [51, 10], [39, -13], [30, -34], [17, -35], [10, -9], [-5, 5], [-17, 15]],
  [[-10, 37], [-9, 59], [5, 59], [14, 72], [32, 71], [45, 57], [65, 54], [80, 73], [143, 71], [177, 51], [139, 35], [121, 20], [110, 1], [93, 20], [76, 7], [66, 24], [44, 12], [34, 31], [20, 40]],
  [[-10, 50], [-5, 58], [1, 59], [2, 51]],
];
function contains([x, y]: Point, polygon: readonly Point[]) {
  let inside = false;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
    const [xi, yi] = polygon[i]; const [xj, yj] = polygon[j];
    if ((yi > y) !== (yj > y) && x < (xj - xi) * (y - yi) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}
const globeDots: { x: number; y: number; land: boolean }[] = [];
for (let y = -122; y <= 122; y += 4.5) {
  for (let x = -122; x <= 122; x += 4.5) {
    const depth = 122 * 122 - x * x - y * y;
    if (depth < 0) continue;
    const latitude = Math.asin(-y / 122) * 180 / Math.PI;
    const longitude = Math.atan2(x, Math.sqrt(depth)) * 180 / Math.PI - 35;
    const land = continents.some(polygon => contains([longitude, latitude], polygon));
    if (land || Math.abs(Math.sqrt(x * x + y * y) - 121) < 2 || (Math.round(y / 4.5) % 7 === 0 && Math.round(x / 4.5) % 2 === 0)) globeDots.push({ x, y, land });
  }
}

export function GlobeArt({ className = '' }: { className?: string }) {
  return <svg className={`terminal-art globe-art ${className}`} viewBox="0 0 330 280" fill="currentColor" aria-hidden="true">
    <g transform="translate(165 140)">{globeDots.map(({ x, y, land }, i) => <circle key={i} cx={x} cy={y} r={land ? 1.1 : .8} opacity={land ? .9 : .35} />)}</g>
    <path d="M6 104h27M15 127h19M4 151h30M16 176h20M296 104h27M297 127h19M295 151h30M295 176h18" stroke="currentColor" strokeDasharray="1 5" opacity=".4" />
  </svg>;
}
export function RouterArt() {
  return <svg className="terminal-art router-art" viewBox="0 0 390 240" fill="none" stroke="currentColor" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" strokeDasharray=".1 5" aria-hidden="true">
    <path d="M74 151V38q0-12 8-12t8 12v106M144 139V24q0-12 8-12t8 12v111M233 139V24q0-12 8-12t8 12v119M307 151V38q0-12 8-12t8 12v121" />
    <path d="m46 162 45-28 234 16 21 33-48 37-246-20Zm0 0 252 18 48 3M298 180v40M52 200v-31M79 141l236 15M65 151l261 16M102 144l-24 18M140 146l-24 18M178 148l-24 18M216 150l-24 18M254 152l-24 18M292 154l-24 18" />
    <g fill="currentColor" stroke="none"><circle cx="156" cy="190" r="3" /><circle cx="171" cy="191" r="3" /><circle cx="186" cy="192" r="3" /></g>
  </svg>;
}
export function CupMark({ className = '' }: { className?: string }) {
  return <svg className={`cup-mark ${className}`} viewBox="0 0 48 48" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M8 23h27v9a13.5 13.5 0 0 1-27 0Zm27 2h4a5 5 0 0 1 0 10h-5M4 42h34l5-5M17 18c7-5-5-6 1-12M26 18c7-5-5-6 1-12" /></svg>;
}
