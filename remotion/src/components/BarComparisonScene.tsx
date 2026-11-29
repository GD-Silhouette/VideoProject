import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { BarComparisonVisual } from "../types/episode";
import { SETTLE_FRAMES, TABULAR, ThemeTokens } from "../theme";
import { useLayout } from "../lib/layout";
import { approxTextWidth, fitFontSize, formatValue } from "../lib/format";
import { SceneFrame, SceneHeader, SourceLine, estimateChromeHeight } from "./SceneFrame";

/**
 * Horizontal bar comparison. Horizontal bars keep long country/company labels
 * readable; on 9:16 the label sits above its bar instead of beside it.
 */
export const BarComparisonScene: React.FC<{ visual: BarComparisonVisual; t: ThemeTokens }> = ({
  visual,
  t,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const L = useLayout();
  const items = visual.items;
  const n = Math.max(1, items.length);
  const { unit_prefix: pre, unit_suffix: suf } = visual;

  const width = L.contentWidth;
  const height = Math.max(
    300,
    L.contentHeight -
      estimateChromeHeight(visual.title, visual.subtitle, !!visual.source, width, L.isVertical),
  );

  const maxAbs = Math.max(...items.map((i) => Math.abs(i.value)), 1e-9);
  const hasNeg = items.some((i) => i.value < 0);

  const stacked = L.isVertical; // label above bar
  const rowH = height / n;
  const labelFontBase = stacked ? 34 : 32;
  const longestLabel = items.reduce((m, i) => (i.label.length > m.length ? i.label : m), "");
  const labelColW = stacked ? width : Math.min(width * 0.32, Math.max(160, approxTextWidth(longestLabel, labelFontBase) + 24));
  const labelFont = fitFontSize(longestLabel, labelColW - 24, labelFontBase, 20, stacked ? 1 : 2);
  const valueFont = stacked ? 34 : 32;
  const valueTexts = items.map((i) => formatValue(i.value, pre, suf));
  const valueW = Math.max(...valueTexts.map((s) => approxTextWidth(s, valueFont))) + 24;
  const trackW = (stacked ? width : width - labelColW) - valueW;
  const barH = Math.max(18, Math.min(stacked ? rowH * 0.36 : rowH * 0.56, 84));
  const zeroX = hasNeg ? trackW / 2 : 0;
  const scale = hasNeg ? trackW / 2 / maxAbs : trackW / maxAbs;

  const stagger = Math.min(4, Math.floor(16 / n));

  return (
    <SceneFrame t={t}>
      <SceneHeader t={t} title={visual.title} subtitle={visual.subtitle} />
      <div style={{ height, display: "flex", flexDirection: "column", flexShrink: 0 }}>
        {items.map((item, idx) => {
          const g = spring({
            frame: frame - 4 - idx * stagger,
            fps,
            config: { damping: 22, mass: 0.7, stiffness: 140 },
            durationInFrames: SETTLE_FRAMES - 4 - (n - 1) * stagger,
          });
          const labelIn = interpolate(frame, [idx * stagger, idx * stagger + 12], [0, 1], {
            extrapolateLeft: "clamp",
            extrapolateRight: "clamp",
          });
          const w = Math.abs(item.value) * scale * g;
          const left = item.value < 0 ? zeroX - w : zeroX;
          const color = item.highlight ? (item.value < 0 ? t.alert : t.accent) : t.barMuted;
          // ambient shimmer on highlighted bars
          const glow = item.highlight ? 0.12 + 0.08 * Math.sin(frame / 10 + idx) : 0;
          const shownValue = item.value * Math.min(1, g);
          return (
            <div
              key={idx}
              style={{
                flex: 1,
                display: "flex",
                flexDirection: stacked ? "column" : "row",
                justifyContent: "center",
                alignItems: stacked ? "stretch" : "center",
                minHeight: 0,
              }}
            >
              <div
                style={{
                  width: labelColW,
                  paddingRight: stacked ? 0 : 24,
                  marginBottom: stacked ? 12 : 0,
                  fontSize: labelFont,
                  fontWeight: item.highlight ? 700 : 400,
                  color: item.highlight ? t.text : t.muted,
                  lineHeight: 1.15,
                  textAlign: stacked ? "left" : "right",
                  opacity: labelIn,
                  overflowWrap: "anywhere",
                  overflow: "hidden",
                  display: "-webkit-box",
                  WebkitLineClamp: stacked ? 1 : 2,
                  WebkitBoxOrient: "vertical",
                }}
              >
                {item.label}
              </div>
              <div style={{ position: "relative", width: trackW + valueW, height: barH }}>
                {hasNeg ? (
                  <div
                    style={{
                      position: "absolute",
                      left: zeroX - 1,
                      top: -8,
                      width: 2,
                      height: barH + 16,
                      backgroundColor: t.grid,
                    }}
                  />
                ) : null}
                <div
                  style={{
                    position: "absolute",
                    left,
                    top: 0,
                    width: w,
                    height: barH,
                    backgroundColor: color,
                    borderRadius: 8,
                    boxShadow: item.highlight ? `0 0 0 6px ${hexA(color, glow)}` : "none",
                  }}
                />
                <div
                  style={{
                    position: "absolute",
                    top: 0,
                    height: barH,
                    display: "flex",
                    alignItems: "center",
                    left: item.value < 0 ? undefined : left + w + 16,
                    right: item.value < 0 ? trackW + valueW - (left - 16) : undefined,
                    fontSize: valueFont,
                    fontWeight: 700,
                    color: item.highlight ? t.text : t.muted,
                    whiteSpace: "nowrap",
                    opacity: labelIn,
                    ...TABULAR,
                  }}
                >
                  {formatValue(shownValue, pre, suf, { decimals: decimalsOf(item.value) })}
                </div>
              </div>
            </div>
          );
        })}
      </div>
      <div style={{ flex: 1 }} />
      <SourceLine t={t} source={visual.source} />
    </SceneFrame>
  );
};

const decimalsOf = (v: number): number | undefined => {
  if (Math.abs(v) >= 10_000) return undefined;
  const s = String(v);
  const i = s.indexOf(".");
  return i === -1 ? 0 : Math.min(2, s.length - i - 1);
};

const hexA = (hex: string, a: number): string => {
  const h = hex.replace("#", "");
  const r = parseInt(h.slice(0, 2), 16);
  const g = parseInt(h.slice(2, 4), 16);
  const b = parseInt(h.slice(4, 6), 16);
  return `rgba(${r}, ${g}, ${b}, ${a.toFixed(3)})`;
};
