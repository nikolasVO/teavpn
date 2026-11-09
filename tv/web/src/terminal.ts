/** Static local vector art. No timers, network requests, image/font dependency. */
export const teaMark = `<svg viewBox="0 0 48 48" fill="none" stroke="currentColor" stroke-width="1.4" aria-hidden="true"><path d="M8 24h27v10a11 11 0 0 1-11 10h-5A11 11 0 0 1 8 34V24Zm27 2h4a6 6 0 0 1 0 12h-6M3 44h37M21 19c-8-7 7-8 0-15M28 20c-5-5 5-6 0-11"/></svg>`;
export const countryCode = (id: string) => id.slice(0, 2).toUpperCase();
// Simplified geographic outlines, projected onto the visible hemisphere.
const continents: number[][][] = [[[-168,72],[-132,70],[-126,50],[-119,48],[-112,32],[-98,18],[-87,15],[-80,25],[-81,30],[-64,45],[-52,50],[-60,60],[-83,60],[-95,72],[-120,72],[-150,62]],[[-55,83],[-20,80],[-20,65],[-42,59],[-60,70]],[[-82,12],[-72,11],[-60,5],[-50,-2],[-35,-6],[-40,-22],[-52,-35],[-68,-55],[-73,-44],[-70,-25],[-80,-5]],[[-18,35],[-2,37],[14,33],[31,31],[35,17],[51,11],[44,-12],[33,-32],[20,-35],[13,-18],[10,0],[-5,5],[-18,15]],[[-10,36],[-10,44],[2,50],[8,55],[0,58],[10,71],[29,70],[40,55],[60,55],[80,73],[130,70],[170,60],[155,45],[130,35],[120,20],[105,2],[90,20],[75,5],[67,25],[50,30],[35,30],[30,40],[15,40],[10,36]],[[-8,50],[2,51],[-2,59],[-7,58]],[[44,-12],[50,-15],[47,-25],[44,-23]],[[112,-11],[136,-12],[154,-25],[146,-39],[116,-34]]];
const land = (lon: number, lat: number) => continents.some(polygon => {
  const x=lon*180/Math.PI,y=lat*180/Math.PI;
  let inside=false;
  for(let i=0,j=polygon.length-1;i<polygon.length;j=i++) {
    const a=polygon[i]!,b=polygon[j]!;
    if((a[1]!>y)!==(b[1]!>y) && x<(b[0]!-a[0]!)*(y-a[1]!)/(b[1]!-a[1]!)+a[0]!) inside=!inside;
  }
  return inside;
});
function globe() {
  const dots: string[]=[];
  for(let y=-1;y<=1;y+=.047) for(let x=-1;x<=1;x+=.047) {
    const radius=x*x+y*y;
    if(radius>1) continue;
    const lat=Math.asin(-y), lon=Math.atan2(x,Math.sqrt(Math.max(0,1-radius)))-.45;
    const edge=radius>.94;
    if(land(lon,lat)||edge) dots.push(`<circle cx="${(180+x*143).toFixed(1)}" cy="${(164+y*143).toFixed(1)}" r="${edge?'.8':'1.15'}" opacity="${edge?'.6':'.9'}"/>`);
  }
  return `<svg class="terminal-art globe-art" viewBox="0 0 360 328" fill="currentColor" aria-hidden="true"><path d="M20 164h320M30 130h300M30 198h300" fill="none" stroke="currentColor" stroke-width="1" stroke-dasharray="1 7" opacity=".2"/>${dots.join('')}</svg>`;
}
function router() {
  return `<svg class="terminal-art router-art" viewBox="0 0 360 230" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="1 5" aria-hidden="true"><path d="M72 138V43q0-10 7-10t7 10v87M137 127V30q0-10 7-10t7 10v92M210 127V30q0-10 7-10t7 10v103M278 137V42q0-10 7-10t7 10v112M40 158l53-31 225 17-45 39L40 172v-14l233 12 45-26v39l-45 32-233-18v-39m233 12v45M64 151l210 13M81 140l207 15"/><path d="M139 187h1m15 1h1m15 1h1m15 1h1" stroke-width="5" stroke-dasharray="0 15"/></svg>`;
}
export function terminalArt(type: 'globe' | 'router') { return type === 'globe' ? globe() : router(); }
