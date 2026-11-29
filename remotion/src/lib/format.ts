const trimZeros = (s: string): string =>
  s.includes(".") ? s.replace(/\.?0+$/, "") : s;

const UNITS: Array<[number, string]> = [
  [1e12, "T"],
  [1e9, "B"],
  [1e6, "M"],
  [1e3, "K"],
];

/**
 * Clean, compact number formatting for charts and counters.
 *   1_400_000_000_000 -> "1.4T"   42.84 -> "42.8"   12345 -> "12.3K"
 * `decimals` (if given) is used for values below the compact threshold.
 */
export const formatNumber = (
  value: number,
  opts: { decimals?: number; compactFrom?: number } = {},
): string => {
  if (!Number.isFinite(value)) return "–";
  const { decimals, compactFrom = 10_000 } = opts;
  const abs = Math.abs(value);
  const sign = value < 0 ? "-" : "";
  if (abs >= compactFrom) {
    for (const [div, unit] of UNITS) {
      if (abs >= div) {
        const scaled = abs / div;
        const d = scaled >= 100 ? 0 : 1;
        return `${sign}${trimZeros(scaled.toFixed(d))}${unit}`;
      }
    }
  }
  const d =
    decimals ?? (Number.isInteger(value) ? 0 : abs < 10 ? 2 : 1);
  const fixed = abs.toFixed(d);
  const [int, frac] = fixed.split(".");
  const withCommas = int.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
  const out = frac !== undefined ? `${withCommas}.${frac}` : withCommas;
  return `${sign}${decimals === undefined ? trimZeros(out) : out}`;
};

export const formatValue = (
  value: number,
  prefix = "",
  suffix = "",
  opts?: { decimals?: number; compactFrom?: number },
): string => {
  const n = formatNumber(value, opts);
  // Keep the minus sign in front of a currency prefix: -$1.2B
  if (n.startsWith("-") && prefix) return `-${prefix}${n.slice(1)}${suffix}`;
  return `${prefix}${n}${suffix}`;
};

/** "Nice" axis ticks covering [min, max]. */
export const niceTicks = (min: number, max: number, count = 5): number[] => {
  if (min === max) {
    const pad = Math.abs(min) || 1;
    min -= pad;
    max += pad;
  }
  const span = max - min;
  const step0 = span / Math.max(1, count - 1);
  const mag = Math.pow(10, Math.floor(Math.log10(step0)));
  const norm = step0 / mag;
  const step = (norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 2.5 ? 2.5 : norm <= 5 ? 5 : 10) * mag;
  const start = Math.floor(min / step) * step;
  const end = Math.ceil(max / step) * step;
  const ticks: number[] = [];
  for (let v = start; v <= end + step / 2; v += step) {
    ticks.push(Math.abs(v) < step / 1e6 ? 0 : v);
  }
  return ticks;
};

/** Approximate rendered width of bold Arial text. */
export const approxTextWidth = (text: string, fontSize: number): number =>
  text.length * fontSize * 0.56;

/**
 * Responsive font scaling: shrink so the text fits within `maxWidth` across at
 * most `maxLines` lines, never below `minSize`.
 */
export const fitFontSize = (
  text: string,
  maxWidth: number,
  baseSize: number,
  minSize: number,
  maxLines = 1,
): number => {
  const longestWord = text
    .split(/\s+/)
    .reduce((m, w) => Math.max(m, w.length), 0);
  const byLines = (maxWidth * maxLines) / Math.max(1, text.length * 0.56 * 1.08);
  const byWord = maxWidth / Math.max(1, longestWord * 0.6);
  return Math.max(minSize, Math.min(baseSize, byLines, byWord));
};
