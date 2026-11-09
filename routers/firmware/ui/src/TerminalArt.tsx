// Static SVG geometry: no downloaded assets, timers or motion loop.
export function TeaMark() {
  return <svg viewBox="0 0 48 48" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M9 22h26v9c0 8-26 8-26 0V22Zm26 2h4c6 0 5 10-4 10M5 39h35M20 17c-8-7 8-6 0-14M28 17c-7-5 5-6 1-11"/></svg>;
}

export function DotRouter({ className = '' }: { className?: string }) {
  return <svg className={`terminal-art dot-router ${className}`} viewBox="0 0 360 215" fill="none" aria-hidden="true">
    <g stroke="currentColor" strokeWidth="2.5" strokeDasharray=".6 5" strokeLinecap="round" strokeLinejoin="round">
      <path d="M49 144 91 116h206l-33 36H49v31l216 12 35-31v-48M49 183l216 12v-43M74 143l27-19h173l-18 20H74ZM93 116V28q0-10 8-10t8 10v88M151 116V20q0-10 8-10t8 10v96M216 116V20q0-10 8-10t8 10v96M277 116V28q0-10 8-10t8 10v88M82 131h184M99 125l-8 20m28-20-7 20m28-20-6 20m27-20-5 20m26-20-4 20m25-20-3 20m25-20-2 20"/>
    </g><g fill="currentColor"><circle cx="143" cy="172" r="2.3"/><circle cx="157" cy="173" r="2.3"/><circle cx="171" cy="174" r="2.3"/><circle cx="185" cy="175" r="2.3"/></g>
  </svg>;
}

const continents = [
  [[-152, 67], [-130, 74], [-108, 70], [-78, 58], [-61, 47], [-80, 26], [-96, 17], [-108, 31], [-125, 44]],
  [[-81, 12], [-62, 10], [-35, -5], [-47, -27], [-68, -55], [-76, -32]],
  [[-54, 60], [-40, 60], [-20, 76], [-45, 83], [-60, 76]],
  [[-10, 36], [-18, 15], [-8, -1], [10, -8], [20, -35], [35, -24], [51, 12], [34, 31]],
  [[-10, 37], [1, 58], [25, 71], [54, 70], [68, 53], [90, 77], [140, 66], [175, 51], [144, 33], [121, 19], [101, 7], [79, 28], [57, 17], [39, 40], [19, 36]],
  [[113, -22], [130, -12], [152, -25], [145, -39], [118, -35]],
];
function isLand(longitude: number, latitude: number) {
  return continents.some(polygon => {
    let inside = false;
    for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
      const [xi, yi] = polygon[i]!, [xj, yj] = polygon[j]!;
      if ((yi! > latitude) !== (yj! > latitude) && longitude < (xj! - xi!) * (latitude - yi!) / (yj! - yi!) + xi!) inside = !inside;
    }
    return inside;
  });
}
const globeDots = Array.from({ length: 43 }, (_, row) => Array.from({ length: 45 }, (_, column) => {
  const x = (column - 22) / 22, y = (row - 21) / 21;
  if (x * x + y * y > 1) return null;
  const latitude = Math.asin(-y) * 180 / Math.PI;
  const longitude = Math.atan2(x, Math.sqrt(Math.max(0, 1 - x * x - y * y))) * 180 / Math.PI - 25;
  return isLand(longitude, latitude) ? <circle key={`${row}-${column}`} cx={180 + x * 112} cy={128 + y * 112} r="1.1"/> : null;
}));
export function DotGlobe() {
  return <svg className="terminal-art dot-globe" viewBox="0 0 360 256" aria-hidden="true"><g fill="currentColor">{globeDots}</g><circle cx="180" cy="128" r="112" fill="none" stroke="currentColor" strokeWidth="1.5" strokeDasharray="1 5"/><path d="M32 80h296M21 108h318M26 147h309M42 176h276" stroke="currentColor" strokeDasharray="1 6" opacity=".23"/></svg>;
}
