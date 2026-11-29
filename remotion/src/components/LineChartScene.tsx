import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { LineChartVisual } from "../types/episode";
import { SETTLE_FRAMES, TABULAR, ThemeTokens, RADIUS } from "../theme";
import { useLayout } from "../lib/layout";
import { approxTextWidth, formatValue, niceTicks } from "../lib/format";
import { SceneFrame, SceneHeader, SourceLine, estimateChromeHeight } from "./SceneFrame";

export const LineChartScene: React.FC<{ visual: LineChartVisual; t: ThemeTokens }> = ({
  visual,
  t,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const L = useLayout();
  const { points, unit_prefix: pre, unit_suffix: suf } = visual;

  const width = L.contentWidth;
  const height = Math.max(
    300,
    L.contentHeight -
      estimateChromeHeight(visual.title, visual.subtitle, !!visual.source, width, L.isVertical),
  );

  const values = points.map((p) => p.value);
  const rawMin = Math.min(...values);
  const rawMax = Math.max(...values);
  const pad = (rawMax - rawMin || Math.abs(rawMax) || 1) * 0.08;
  const lo = rawMin >= 0 && rawMin - pad < 0 ? 0 : rawMin - pad;
  const ticks = niceTicks(lo, rawMax + pad, L.isVertical ? 5 : 5);
  const yMin = ticks[0];
  const yMax = ticks[ticks.length - 1];

  const axisFont = L.isVertical ? 26 : 24;
  const tickLabels = ticks.map((v) => formatValue(v, pre, suf));
  const yAxisW = Math.max(...tickLabels.map((s) => approxTextWidth(s, axisFont))) + 20;
  const xAxisH = axisFont * 2.2;
  const topPad = 24;
  const rightPad = 30;
  const plotX0 = yAxisW;
  const plotX1 = width - rightPad;
  const plotY0 = topPad;
  const plotY1 = height - xAxisH;

  const n = points.length;
  const xAt = (i: number) => (n <= 1 ? (plotX0 + plotX1) / 2 : plotX0 + ((plotX1 - plotX0) * i) / (n - 1));
  const yAt = (v: number) => plotY1 - ((v - yMin) / (yMax - yMin || 1)) * (plotY1 - plotY0);

  const coords = points.map((p, i) => [xAt(i), yAt(p.value)] as const);
  let totalLen = 0;
  for (let i = 1; i < coords.length; i++) {
    totalLen += Math.hypot(coords[i][0] - coords[i - 1][0], coords[i][1] - coords[i - 1][1]);
  }
  const path = coords.map(([x, y], i) => `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  const area = `${path} L${xAt(n - 1).toFixed(1)},${plotY1} L${xAt(0).toFixed(1)},${plotY1} Z`;

  // Primary animation: line draw completes by SETTLE_FRAMES.
  const draw = interpolate(frame, [6, SETTLE_FRAMES], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: (x) => 1 - Math.pow(1 - x, 3),
  });
  const gridIn = interpolate(frame, [0, 14], [0, 1], { extrapolateRight: "clamp" });

  // X label thinning so labels never collide.
  const maxLabelW = Math.max(...points.map((p) => approxTextWidth(p.label, axisFont)));
  const slot = (plotX1 - plotX0) / Math.max(1, n - 1);
  const every = Math.max(1, Math.ceil((maxLabelW + 16) / Math.max(1, slot)));
  const lastIdx = n - 1;
  const showLabel = new Set<number>();
  for (let i = 0; i < n; i += every) showLabel.add(i);
  if (n > 1) {
    const lastShown = Math.floor((n - 1) / every) * every;
    if (lastShown !== n - 1) {
      // Always label the latest point; drop the previous label if they'd collide.
      if (n - 1 - lastShown < every && lastShown !== 0) showLabel.delete(lastShown);
      showLabel.add(n - 1);
    }
  }

  const hi = visual.highlight_index;
  const hasHi = hi !== null && hi >= 0 && hi < n;
  const hiP = spring({ frame: frame - SETTLE_FRAMES + 8, fps, config: { damping: 14 }, durationInFrames: 20 });
  const pulse = (Math.sin(frame / 7) + 1) / 2; // ambient
  const activeIdx = hasHi ? (hi as number) : lastIdx;

  // Callout placement, clamped inside the plot.
  const calloutFont = L.isVertical ? 30 : 28;
  const calloutMaxW = Math.min(L.isVertical ? width * 0.8 : 560, width - 40);
  let calloutX = 0;
  let calloutY = 0;
  if (visual.callout_text && n > 0) {
    const [ax, ay] = coords[activeIdx];
    const estLines =
      Math.ceil(approxTextWidth(visual.callout_text, calloutFont) / (calloutMaxW - 48)) + (hasHi ? 1 : 0);
    const boxW = Math.min(calloutMaxW, approxTextWidth(visual.callout_text, calloutFont) + 60);
    const boxH = estLines * calloutFont * 1.3 + 48;
    // Line y at any x (linear interpolation) so we can score candidate spots.
    const lineYAt = (x: number): number => {
      if (n === 1) return coords[0][1];
      const f = Math.min(n - 1, Math.max(0, ((x - plotX0) / (plotX1 - plotX0)) * (n - 1)));
      const i = Math.min(n - 2, Math.floor(f));
      return coords[i][1] + (coords[i + 1][1] - coords[i][1]) * (f - i);
    };
    const clampX = (x: number) => Math.min(Math.max(plotX0 + 12, x), plotX1 - boxW);
    const clampY = (y: number) => Math.min(Math.max(plotY0, y), plotY1 - boxH - 8);
    const candidates: Array<[number, number]> = [
      [ax - boxW / 2, ay - boxH - 40],
      [ax - boxW - 40, ay - boxH / 2],
      [ax + 40, ay - boxH / 2],
      [ax - boxW / 2, ay + 40],
      [plotX0 + 12, plotY0],
      [plotX1 - boxW, plotY0],
      [plotX0 + 12, plotY1 - boxH - 8],
      [plotX1 - boxW, plotY1 - boxH - 8],
    ].map(([x, y]) => [clampX(x), clampY(y)] as [number, number]);
    const score = ([x, y]: [number, number]): number => {
      let overlap = 0;
      for (let k = 0; k <= 24; k++) {
        const sx = x + (boxW * k) / 24;
        const ly = lineYAt(sx);
        if (ly > y - 16 && ly < y + boxH + 16) overlap++;
      }
      // Covering the active point is the worst case.
      const coversPoint = ax > x - 20 && ax < x + boxW + 20 && ay > y - 20 && ay < y + boxH + 20;
      const dist = Math.hypot(x + boxW / 2 - ax, y + boxH / 2 - ay);
      return overlap * 100 + (coversPoint ? 10_000 : 0) + dist * 0.05;
    };
    [calloutX, calloutY] = candidates.reduce((best, c) => (score(c) < score(best) ? c : best));
  }

  return (
    <SceneFrame t={t}>
      <SceneHeader t={t} title={visual.title} subtitle={visual.subtitle} />
      <div style={{ position: "relative", width, height, flexShrink: 0 }}>
        <svg width={width} height={height} style={{ overflow: "visible" }}>
          <defs>
            <linearGradient id="lc-area" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={t.accent} stopOpacity={0.22} />
              <stop offset="100%" stopColor={t.accent} stopOpacity={0} />
            </linearGradient>
            <clipPath id="lc-reveal">
              <rect x={0} y={0} width={plotX0 + (plotX1 - plotX0) * draw + 2} height={height} />
            </clipPath>
          </defs>
          {ticks.map((v, i) => (
            <g key={i} opacity={gridIn}>
              <line x1={plotX0} x2={plotX1} y1={yAt(v)} y2={yAt(v)} stroke={t.grid} strokeWidth={2} />
              <text
                x={plotX0 - 16}
                y={yAt(v) + axisFont * 0.35}
                fontSize={axisFont}
                fill={t.muted}
                textAnchor="end"
                style={TABULAR}
              >
                {tickLabels[i]}
              </text>
            </g>
          ))}
          {points.map((p, i) =>
            showLabel.has(i) ? (
              <text
                key={i}
                x={xAt(i)}
                y={plotY1 + axisFont * 1.6}
                fontSize={axisFont}
                fill={t.muted}
                textAnchor={n > 1 && i === 0 ? "start" : n > 1 && i === lastIdx ? "end" : "middle"}
                opacity={gridIn}
                style={TABULAR}
              >
                {p.label}
              </text>
            ) : null,
          )}
          <path d={area} fill="url(#lc-area)" clipPath="url(#lc-reveal)" />
          <path
            d={path}
            fill="none"
            stroke={t.accent}
            strokeWidth={L.isVertical ? 7 : 6}
            strokeLinejoin="round"
            strokeLinecap="round"
            strokeDasharray={totalLen}
            strokeDashoffset={totalLen * (1 - draw)}
          />
          {coords.map(([x, y], i) => {
            const shown = n <= 1 ? draw : draw >= i / (n - 1) - 0.001;
            if (!shown) return null;
            const isHi = hasHi && i === hi;
            return (
              <circle
                key={i}
                cx={x}
                cy={y}
                r={isHi ? 0 : n > 24 ? 0 : L.isVertical ? 7 : 6}
                fill={t.surface}
                stroke={t.accent}
                strokeWidth={3}
              />
            );
          })}
          {n > 0 && draw > 0.98 ? (
            <g>
              <circle
                cx={coords[activeIdx][0]}
                cy={coords[activeIdx][1]}
                r={14 + pulse * 16}
                fill={hasHi ? t.alert : t.accent}
                opacity={0.25 * (1 - pulse) * (hasHi ? hiP : 1)}
              />
              <circle
                cx={coords[activeIdx][0]}
                cy={coords[activeIdx][1]}
                r={(L.isVertical ? 13 : 12) * (hasHi ? hiP : 1)}
                fill={hasHi ? t.alert : t.accent}
                stroke={t.surface}
                strokeWidth={4}
              />
            </g>
          ) : null}
        </svg>
        {visual.callout_text ? (
          <div
            style={{
              position: "absolute",
              left: calloutX,
              top: calloutY,
              maxWidth: calloutMaxW,
              padding: "20px 24px",
              backgroundColor: t.surface,
              borderRadius: RADIUS,
              borderLeft: `6px solid ${hasHi ? t.alert : t.accent}`,
              boxShadow: t.name === "light" ? "0 10px 30px rgba(15,23,42,0.10)" : "0 10px 30px rgba(0,0,0,0.35)",
              fontSize: calloutFont,
              fontWeight: 700,
              lineHeight: 1.25,
              opacity: hiP,
              transform: `translateY(${(1 - hiP) * 14}px)`,
              overflowWrap: "anywhere",
              ...TABULAR,
            }}
          >
            {hasHi ? (
              <div style={{ color: t.alert, fontSize: calloutFont * 0.8, marginBottom: 6 }}>
                {points[hi as number].label} · {formatValue(points[hi as number].value, pre, suf)}
              </div>
            ) : null}
            {visual.callout_text}
          </div>
        ) : null}
      </div>
      <div style={{ flex: 1 }} />
      <SourceLine t={t} source={visual.source} />
    </SceneFrame>
  );
};
