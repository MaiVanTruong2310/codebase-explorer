/**
 * Hình học bông tuyết "Graph Flake" (viewBox 64x64, tâm 32,32), dùng chung cho logo
 * (BrandMark) và hiệu ứng mọc dần trên hero (SnowflakeGrow).
 *
 * 6 nhánh từ nút tâm; mỗi nhánh tách đôi ở giữa như lời gọi lan sang tầng sau.
 */

export type Pt = readonly [number, number];

export function flakePoint(r: number, deg: number, from: Pt = [32, 32]): Pt {
  const a = ((deg - 90) * Math.PI) / 180;
  return [+(from[0] + r * Math.cos(a)).toFixed(2), +(from[1] + r * Math.sin(a)).toFixed(2)];
}

export interface FlakeGeometry {
  /** Cạnh từ nút tâm tới đầu nhánh. */
  spokes: [Pt, Pt][];
  /** Cạnh tách đôi từ giữa nhánh. */
  twigs: [Pt, Pt][];
  /** Nút ở đầu 6 nhánh. */
  tips: Pt[];
  /** Nút ở đầu các nhánh phụ. */
  buds: Pt[];
}

export const FLAKE: FlakeGeometry = (() => {
  const spokes: [Pt, Pt][] = [];
  const twigs: [Pt, Pt][] = [];
  const tips: Pt[] = [];
  const buds: Pt[] = [];
  for (let k = 0; k < 6; k += 1) {
    const deg = k * 60;
    const tip = flakePoint(25, deg);
    const mid = flakePoint(14.5, deg);
    spokes.push([flakePoint(4.2, deg), tip]);
    tips.push(tip);
    for (const side of [-40, 40]) {
      const bud = flakePoint(9, deg + side, mid);
      twigs.push([mid, bud]);
      buds.push(bud);
    }
  }
  return { spokes, twigs, tips, buds };
})();

/** Chuỗi SVG một màu của bông tuyết (cho nơi không nhận component React, như Cytoscape). */
export function flakeSvg(color: string): string {
  const line = ([a, b]: [Pt, Pt], w: number) =>
    `<line x1='${a[0]}' y1='${a[1]}' x2='${b[0]}' y2='${b[1]}' stroke-width='${w}'/>`;
  const dot = ([x, y]: Pt, r: number) => `<circle cx='${x}' cy='${y}' r='${r}'/>`;
  return (
    `<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'>` +
    `<g stroke='${color}' fill='${color}' stroke-linecap='round'>` +
    FLAKE.spokes.map((s) => line(s, 3)).join("") +
    FLAKE.twigs.map((t) => line(t, 2.4)).join("") +
    dot([32, 32], 4.2) +
    FLAKE.tips.map((p) => dot(p, 3)).join("") +
    FLAKE.buds.map((p) => dot(p, 2.1)).join("") +
    `</g></svg>`
  );
}
