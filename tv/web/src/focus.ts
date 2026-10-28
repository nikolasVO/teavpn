export type Direction = 'left' | 'right' | 'up' | 'down';
export interface Box { id: string; x: number; y: number; width: number; height: number }
/** Choose a visible control in the requested half-plane, preferring the same row/column. */
export function nextFocus(boxes: readonly Box[], current: string, direction: Direction): string | null {
  const from = boxes.find(box => box.id === current);
  if (!from) return boxes[0]?.id ?? null;
  const horizontal = direction === 'left' || direction === 'right';
  const sign = direction === 'left' || direction === 'up' ? -1 : 1;
  let best: { id: string; score: number } | null = null;
  for (const box of boxes) {
    if (box.id === current || box.width <= 0 || box.height <= 0) continue;
    const dx = box.x + box.width / 2 - from.x - from.width / 2;
    const dy = box.y + box.height / 2 - from.y - from.height / 2;
    const forward = (horizontal ? dx : dy) * sign;
    if (forward < 1) continue;
    const cross = Math.abs(horizontal ? dy : dx);
    const overlap = horizontal
      ? Math.min(box.y + box.height, from.y + from.height) - Math.max(box.y, from.y)
      : Math.min(box.x + box.width, from.x + from.width) - Math.max(box.x, from.x);
    const score = forward + cross * 2 + (overlap > 0 ? 0 : 10000);
    if (!best || score < best.score) best = { id: box.id, score };
  }
  return best?.id ?? current;
}
export function remoteKey(key: string, code: number): Direction | 'ok' | 'back' | null {
  const keys: Record<string, Direction | 'ok' | 'back'> = {
    ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'up', ArrowDown: 'down',
    Enter: 'ok', Escape: 'back', Backspace: 'back', GoBack: 'back', BrowserBack: 'back', Back: 'back',
  };
  return keys[key] ?? ({ 37:'left', 38:'up', 39:'right', 40:'down', 13:'ok', 461:'back', 10009:'back' } as const)[code as 37] ?? null;
}
