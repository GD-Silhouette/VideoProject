import React from "react";
import { interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import type { TitleCardVisual } from "../types/episode";
import { ThemeTokens } from "../theme";
import { useLayout } from "../lib/layout";
import { fitFontSize } from "../lib/format";
import { SceneFrame } from "./SceneFrame";

export const TitleCard: React.FC<{ visual: TitleCardVisual; t: ThemeTokens }> = ({
  visual,
  t,
}) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const { contentWidth, isVertical } = useLayout();

  const kickerIn = spring({ frame, fps, config: { damping: 200 }, durationInFrames: 18 });
  const headIn = spring({ frame: frame - 6, fps, config: { damping: 18, mass: 0.8 }, durationInFrames: 30 });
  const subIn = interpolate(frame, [18, 36], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const rule = spring({ frame: frame - 4, fps, config: { damping: 200 }, durationInFrames: 34 });
  // ambient: slow pulse on the accent rule
  const pulse = 0.85 + 0.15 * Math.sin(frame / 18);

  const headSize = fitFontSize(visual.headline, contentWidth, isVertical ? 104 : 112, 52, isVertical ? 5 : 3);
  const subSize = isVertical ? 38 : 38;

  return (
    <SceneFrame t={t}>
      <div
        style={{
          flex: 1,
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          maxWidth: isVertical ? "100%" : 1500,
        }}
      >
        <div
          style={{
            opacity: kickerIn,
            transform: `translateY(${(1 - kickerIn) * 16}px)`,
            fontSize: isVertical ? 30 : 28,
            fontWeight: 700,
            letterSpacing: 4,
            textTransform: "uppercase",
            color: t.accent,
            marginBottom: 28,
            overflowWrap: "anywhere",
          }}
        >
          {visual.kicker}
        </div>
        <div
          style={{
            opacity: headIn,
            transform: `translateY(${(1 - headIn) * 40}px)`,
            fontSize: headSize,
            fontWeight: 800,
            lineHeight: 1.04,
            letterSpacing: -1.5,
            overflowWrap: "anywhere",
          }}
        >
          {visual.headline}
        </div>
        <div
          style={{
            height: 8,
            width: `${rule * (isVertical ? 40 : 22)}%`,
            backgroundColor: t.accent,
            opacity: pulse,
            borderRadius: 4,
            margin: "40px 0 36px",
          }}
        />
        <div
          style={{
            opacity: subIn,
            fontSize: subSize,
            lineHeight: 1.35,
            color: t.muted,
            maxWidth: isVertical ? "100%" : 1300,
            overflowWrap: "anywhere",
          }}
        >
          {visual.subtitle}
        </div>
      </div>
      {visual.source_label ? (
        <div
          style={{
            opacity: subIn,
            fontSize: isVertical ? 24 : 22,
            color: t.muted,
            letterSpacing: 1,
            textTransform: "uppercase",
            flexShrink: 0,
          }}
        >
          {visual.source_label}
        </div>
      ) : null}
    </SceneFrame>
  );
};
