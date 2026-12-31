import { LEVELS } from "./format.js";

const SCALE = 10; // canvas pixels per forecast cell
const rgb = LEVELS.map(({ color }) => [1, 3, 5].map((i) => parseInt(color.slice(i, i + 2), 16)));

/** Paints one forecast hour as a smooth image. `metric` is "all" or one weather type. */
export function paintHeat(heat, hour, metric) {
  const { cols, rows, cells } = heat;
  const grid = new Float32Array(cols * rows).fill(-1);
  for (const c of cells) {
    const values = metric === "all" ? [c.wind[hour], c.rain[hour], c.snow[hour]] : [c[metric][hour]];
    if (values[0] !== null) grid[c.row * cols + c.col] = Math.max(...values);
  }

  const canvas = document.createElement("canvas");
  canvas.width = cols * SCALE;
  canvas.height = rows * SCALE;
  const ctx = canvas.getContext("2d");
  const image = ctx.createImageData(canvas.width, canvas.height);
  for (let y = 0, at = 0; y < canvas.height; y++) {
    const gy = (y + 0.5) / SCALE - 0.5;
    const y0 = Math.floor(gy);
    for (let x = 0; x < canvas.width; x++, at += 4) {
      const gx = (x + 0.5) / SCALE - 0.5;
      const x0 = Math.floor(gx);
      // Blend the four nearest cells, skipping those outside the corridor.
      let sum = 0;
      let weight = 0;
      for (let j = 0; j < 2; j++) {
        for (let i = 0; i < 2; i++) {
          const cx = x0 + i;
          const cy = y0 + j;
          if (cx < 0 || cy < 0 || cx >= cols || cy >= rows) continue;
          const v = grid[cy * cols + cx];
          if (v < 0) continue;
          const w = (1 - Math.abs(gx - cx)) * (1 - Math.abs(gy - cy));
          sum += v * w;
          weight += w;
        }
      }
      if (weight < 0.01) continue;
      const value = sum / weight;
      const low = Math.min(4, Math.floor(value));
      // Hold each level's own colour, then blend near the next threshold.
      const mix = Math.max(0, (value - low - 0.7) / 0.3);
      const [a, b] = [rgb[low], rgb[Math.min(4, low + 1)]];
      for (let k = 0; k < 3; k++) image.data[at + k] = a[k] + (b[k] - a[k]) * mix;
      const strength = 0.32 + 0.34 * Math.min(1, value);
      image.data[at + 3] = 255 * strength * Math.min(1, weight * 1.5);
    }
  }
  ctx.putImageData(image, 0, 0);
  return canvas.toDataURL();
}
