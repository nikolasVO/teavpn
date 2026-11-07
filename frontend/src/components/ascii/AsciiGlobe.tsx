const continents = [
  [[-168,68],[-132,73],[-103,80],[-58,53],[-60,42],[-82,24],[-101,16],[-113,31],[-129,48],[-158,59]],
  [[-81,12],[-61,11],[-35,-7],[-41,-22],[-54,-55],[-70,-48],[-77,-15]],
  [[-52,82],[-22,75],[-36,59],[-48,61],[-61,73]],
  [[-11,36],[-10,58],[9,72],[28,71],[40,57],[27,41],[47,30],[42,12],[26,-34],[13,-35],[7,-13],[-16,12]],
  [[28,72],[80,77],[158,62],[178,50],[145,32],[122,21],[108,0],[79,9],[61,27],[35,34]],
];
function contains(x: number, y: number, polygon: number[][]): boolean {
  let inside = false;
  for (let i = 0, j = polygon.length - 1; i < polygon.length; j = i++) {
    const a = polygon[i], b = polygon[j];
    if ((a[1] > y) !== (b[1] > y) && x < (b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0]) inside = !inside;
  }
  return inside;
}
// Static geometry is shared across renders; there is no animation timer or network asset.
const dots: [number, number, number][] = [];
for (let row = -35; row <= 35; row++) for (let col = -40; col <= 40; col++) {
  const x = col / 40, y = row / 35, r = x*x+y*y;
  if (r > 1) continue;
  const longitude = Math.atan2(x, Math.sqrt(1-r))*180/Math.PI-28;
  const latitude = Math.asin(-y)*180/Math.PI;
  if (continents.some(p => contains(longitude, latitude, p)) || r > .95) {
    dots.push([180+x*108, 120+y*108, .55+.45*Math.sqrt(1-r)]);
  }
}
export function AsciiGlobe({ className }: { className?: string }) {
  return <svg className={className} viewBox="0 0 360 240" fill="currentColor" aria-hidden="true" focusable="false">
    {dots.map(([x,y,opacity], i) => <circle key={i} cx={x} cy={y} r=".85" opacity={opacity} />)}
  </svg>;
}
