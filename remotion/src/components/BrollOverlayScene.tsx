import React from "react";
import {
  AbsoluteFill,
  OffthreadVideo,
  interpolate,
  spring,
  staticFile,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import type { BrollOverlayVisual, MetricCalloutVisual } from "../types/episode";
import { FONT_FAMILY, SETTLE_FRAMES, TABULAR, ThemeTokens } from "../theme";
import { useLayout } from "../lib/layout";
import { fitFontSize } from "../lib/format";
import { MetricCalloutScene } from "./MetricCalloutScene";

const FADE = 8;
const SCRIM =
  "linear-gradient(to top, rgba(15, 23, 42, 0.88) 0%, rgba(15, 23, 42, 0.35) 55%, rgba(15, 23, 42, 0.45) 100%)";

/** What the scene shows when no stock clip is available (never a blank frame). */
export const brollFallback = (v: BrollOverlayVisual): MetricCalloutVisual => ({
  template: "metric_callout",
  title: v.fallback_metric.title,
  metric_value: v.fallback_metric.metric_value,
  prefix: v.fallback_metric.prefix,
  suffix: v.fallback_metric.suffix,
  decimals: v.fallback_metric.decimals,
  context_line: v.fallback_metric.context_line,
  source: v.source_label.replace(/^Source:\s*/i, ""),
});

/**
 * Full-bleed stock footage with a slow push-in, a legibility scrim and a
 * minimalist lower third. Falls back to a metric callout if video_file is null.
 */
export const BrollOverlayScene: React.FC<{ visual: BrollOverlayVisual; t: ThemeTokens }> = ({
  visual,
  t,
}) => {
  const frame = useCurrentFrame();
  const { fps, durationInFrames } = useVideoConfig();
  const L = useLayout();

  if (!visual.video_file) {
    return <MetricCalloutScene visual={brollFallback(visual)} t={t} />;
  }

  const fadeOut = Math.max(FADE + 1, durationInFrames - FADE);
  const opacity = interpolate(frame, [0, FADE, fadeOut, durationInFrames], [0, 1, 1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const drift = interpolate(frame, [0, Math.max(1, durationInFrames)], [1, 1.06], {
    extrapolateRight: "clamp",
  });

  const kickerIn = spring({ frame: frame - 4, fps, config: { damping: 200 }, durationInFrames: 18 });
  const headIn = spring({ frame: frame - 8, fps, config: { damping: 20, mass: 0.8 }, durationInFrames: SETTLE_FRAMES - 8 });
  const badgeIn = spring({ frame: frame - 18, fps, config: { damping: 14 }, durationInFrames: SETTLE_FRAMES - 18 });
  const sourceIn = interpolate(frame, [24, SETTLE_FRAMES], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const rule = spring({ frame: frame - 4, fps, config: { damping: 200 }, durationInFrames: 30 });

  const maxW = L.isVertical ? L.contentWidth : Math.min(L.contentWidth, 1400);
  const headSize = fitFontSize(visual.headline, maxW, L.isVertical ? 84 : 96, 48, L.isVertical ? 4 : 2);
  const kickerSize = L.isVertical ? 30 : 28;
  const badgeSize = L.isVertical ? 34 : 32;

  return (
    <AbsoluteFill style={{ backgroundColor: "#0F172A", fontFamily: FONT_FAMILY, opacity }}>
      <AbsoluteFill style={{ transform: `scale(${drift})` }}>
        <OffthreadVideo
          src={staticFile(visual.video_file)}
          muted
          style={{ width: "100%", height: "100%", objectFit: "cover" }}
        />
      </AbsoluteFill>
      <AbsoluteFill style={{ background: SCRIM }} />
      <AbsoluteFill
        style={{
          paddingLeft: L.padX,
          paddingRight: L.padX,
          paddingTop: L.padTop,
          // On 9:16 this already reserves the 180px UI zone + the caption band.
          paddingBottom: L.padBottom + (L.isVertical ? 24 : 0),
          display: "flex",
          flexDirection: "column",
          justifyContent: "flex-end",
          color: "#F8FAFC",
        }}
      >
        <div style={{ maxWidth: maxW }}>
          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: 18,
              opacity: kickerIn,
              transform: `translateY(${(1 - kickerIn) * 14}px)`,
              marginBottom: 22,
            }}
          >
            <div style={{ width: 56 * rule, height: 6, borderRadius: 3, backgroundColor: t.accent }} />
            <div
              style={{
                fontSize: kickerSize,
                fontWeight: 700,
                letterSpacing: 4,
                textTransform: "uppercase",
                overflowWrap: "anywhere",
              }}
            >
              {visual.kicker}
            </div>
          </div>
          <div
            style={{
              fontSize: headSize,
              fontWeight: 800,
              lineHeight: 1.05,
              letterSpacing: -1.2,
              opacity: headIn,
              transform: `translateY(${(1 - headIn) * 34}px)`,
              textShadow: "0 2px 24px rgba(0,0,0,0.35)",
              overflowWrap: "anywhere",
              textWrap: "balance", // no single orphaned word on line 2
            }}
          >
            {visual.headline}
          </div>
          {visual.stat_badge ? (
            <div
              style={{
                display: "inline-block",
                marginTop: 30,
                padding: "12px 26px",
                borderRadius: 999,
                backgroundColor: t.accent,
                color: "#FFFFFF",
                fontSize: badgeSize,
                fontWeight: 700,
                opacity: badgeIn,
                transform: `scale(${0.85 + 0.15 * badgeIn})`,
                transformOrigin: "left center",
                maxWidth: "100%",
                overflowWrap: "anywhere",
                ...TABULAR,
              }}
            >
              {visual.stat_badge}
            </div>
          ) : null}
          {visual.source_label ? (
            <div
              style={{
                marginTop: 26,
                fontSize: L.isVertical ? 24 : 22,
                color: "rgba(248, 250, 252, 0.72)",
                opacity: sourceIn,
                overflowWrap: "anywhere",
              }}
            >
              {visual.source_label}
            </div>
          ) : null}
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
