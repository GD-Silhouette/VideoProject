import React from "react";
import {
  AbsoluteFill,
  interpolate,
  spring,
  useCurrentFrame,
  useVideoConfig,
} from "remotion";
import { FONT_FAMILY, ThemeTokens } from "../theme";
import { useLayout } from "../lib/layout";
import { fitFontSize } from "../lib/format";

const FADE = 8;

/**
 * Shared scene shell: background, safe-area padding, scene fade in/out and a
 * gentle continuous scale drift so no frame ever looks frozen.
 */
export const SceneFrame: React.FC<{
  t: ThemeTokens;
  children: React.ReactNode;
}> = ({ t, children }) => {
  const frame = useCurrentFrame();
  const { durationInFrames } = useVideoConfig();
  const { padX, padTop, padBottom } = useLayout();

  const fadeOut = Math.max(FADE + 1, durationInFrames - FADE);
  const opacity = interpolate(
    frame,
    [0, FADE, fadeOut, durationInFrames],
    [0, 1, 1, 0],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" },
  );
  const drift = interpolate(frame, [0, Math.max(1, durationInFrames)], [1, 1.015], {
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill style={{ backgroundColor: t.background, fontFamily: FONT_FAMILY }}>
      <AbsoluteFill
        style={{
          opacity,
          transform: `scale(${drift})`,
          paddingLeft: padX,
          paddingRight: padX,
          paddingTop: padTop,
          paddingBottom: padBottom,
          display: "flex",
          flexDirection: "column",
          color: t.text,
        }}
      >
        {children}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

/** Title + subtitle block that slides up into place within ~20 frames. */
export const SceneHeader: React.FC<{
  t: ThemeTokens;
  title: string;
  subtitle?: string;
}> = ({ t, title, subtitle }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const { contentWidth, isVertical } = useLayout();
  const p = spring({ frame, fps, config: { damping: 200 }, durationInFrames: 20 });
  const titleSize = fitFontSize(title, contentWidth, isVertical ? 68 : 64, 36, 2);
  const subSize = isVertical ? 34 : 30;
  return (
    <div
      style={{
        opacity: p,
        transform: `translateY(${(1 - p) * 24}px)`,
        marginBottom: isVertical ? 48 : 40,
        flexShrink: 0,
      }}
    >
      <div
        style={{
          fontSize: titleSize,
          fontWeight: 700,
          lineHeight: 1.12,
          letterSpacing: -0.5,
          overflowWrap: "anywhere",
        }}
      >
        {title}
      </div>
      {subtitle ? (
        <div
          style={{
            marginTop: 14,
            fontSize: subSize,
            color: t.muted,
            lineHeight: 1.3,
            overflowWrap: "anywhere",
          }}
        >
          {subtitle}
        </div>
      ) : null}
    </div>
  );
};

export const SourceLine: React.FC<{ t: ThemeTokens; source: string }> = ({
  t,
  source,
}) => {
  const frame = useCurrentFrame();
  const { isVertical } = useLayout();
  const o = interpolate(frame, [20, 35], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  if (!source) return null;
  return (
    <div
      style={{
        opacity: o,
        marginTop: isVertical ? 28 : 24,
        fontSize: isVertical ? 24 : 22,
        color: t.muted,
        flexShrink: 0,
        overflowWrap: "anywhere",
      }}
    >
      Source: {source}
    </div>
  );
};

/** Conservative estimate of SceneHeader + SourceLine height, for sizing SVG charts. */
export const estimateChromeHeight = (
  title: string,
  subtitle: string,
  hasSource: boolean,
  contentWidth: number,
  isVertical: boolean,
): number => {
  const titleSize = fitFontSize(title, contentWidth, isVertical ? 68 : 64, 36, 2);
  const titleLines = Math.max(1, Math.ceil((title.length * titleSize * 0.58) / contentWidth));
  const subSize = isVertical ? 34 : 30;
  const subLines = subtitle
    ? Math.max(1, Math.ceil((subtitle.length * subSize * 0.52) / contentWidth))
    : 0;
  const header =
    titleLines * titleSize * 1.12 +
    (subtitle ? 14 + subLines * subSize * 1.3 : 0) +
    (isVertical ? 48 : 40);
  const source = hasSource ? (isVertical ? 28 + 24 * 1.25 * 2 : 24 + 22 * 1.25) : 0;
  return header + source + 8;
};
