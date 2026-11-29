import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig, Easing } from "remotion";
import type { MetricCalloutVisual } from "../types/episode";
import { SETTLE_FRAMES, TABULAR, ThemeTokens, RADIUS } from "../theme";
import { useLayout } from "../lib/layout";
import { fitFontSize, formatNumber } from "../lib/format";
import { SceneFrame, SourceLine } from "./SceneFrame";

export const MetricCalloutScene: React.FC<{ visual: MetricCalloutVisual; t: ThemeTokens }> = ({
  visual,
  t,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const L = useLayout();

  const count = interpolate(frame, [4, SETTLE_FRAMES], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.cubic),
  });
  const cardIn = spring({ frame, fps, config: { damping: 200 }, durationInFrames: 18 });
  const ctxIn = interpolate(frame, [SETTLE_FRAMES - 10, SETTLE_FRAMES + 6], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const breathe = 1 + 0.012 * Math.sin(frame / 16); // ambient

  const decimals = Math.max(0, Math.min(4, Math.round(visual.decimals)));
  const finalText = `${visual.prefix}${formatNumber(visual.metric_value, { decimals, compactFrom: 1e9 })}${visual.suffix}`;
  const liveText = `${visual.prefix}${formatNumber(visual.metric_value * count, { decimals, compactFrom: 1e9 })}${visual.suffix}`;

  const innerW = L.contentWidth - (L.isVertical ? 96 : 160);
  // Size from the final string so the number never grows past the frame mid-count.
  const metricSize = fitFontSize(finalText.replace(/\s/g, "0"), innerW, L.isVertical ? 190 : 220, 80, 1);
  const titleSize = fitFontSize(visual.title, innerW, L.isVertical ? 46 : 48, 28, 3);

  return (
    <SceneFrame t={t}>
      <div style={{ flex: 1, display: "flex", alignItems: "center", justifyContent: "center" }}>
        <div
          style={{
            width: "100%",
            maxWidth: L.isVertical ? "100%" : 1500,
            backgroundColor: t.surface,
            borderRadius: RADIUS * 1.5,
            padding: L.isVertical ? "64px 48px" : "80px 80px",
            boxShadow: t.name === "light" ? "0 20px 60px rgba(15,23,42,0.08)" : "0 20px 60px rgba(0,0,0,0.35)",
            opacity: cardIn,
            transform: `translateY(${(1 - cardIn) * 30}px)`,
            textAlign: "center",
          }}
        >
          <div
            style={{
              fontSize: titleSize,
              fontWeight: 700,
              color: t.muted,
              lineHeight: 1.2,
              overflowWrap: "anywhere",
            }}
          >
            {visual.title}
          </div>
          <div
            style={{
              fontSize: metricSize,
              fontWeight: 800,
              color: t.accent,
              lineHeight: 1.05,
              margin: L.isVertical ? "40px 0" : "36px 0",
              letterSpacing: -2,
              whiteSpace: "nowrap",
              transform: `scale(${breathe})`,
              ...TABULAR,
            }}
          >
            {liveText}
          </div>
          <div
            style={{
              fontSize: L.isVertical ? 40 : 40,
              lineHeight: 1.3,
              opacity: ctxIn,
              transform: `translateY(${(1 - ctxIn) * 12}px)`,
              overflowWrap: "anywhere",
            }}
          >
            {visual.context_line}
          </div>
        </div>
      </div>
      <SourceLine t={t} source={visual.source} />
    </SceneFrame>
  );
};
