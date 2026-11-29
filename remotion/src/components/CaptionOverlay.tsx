import React, { useMemo } from "react";
import { AbsoluteFill, useCurrentFrame, useVideoConfig } from "remotion";
import { FONT_FAMILY, SAFE, VERTICAL_CAPTION_BAND } from "../theme";

interface Group {
  words: string[];
  start: number;
  end: number;
}

const MAX_WORDS = 4;
const MAX_CHARS = 22;

/**
 * Splits narration into short word groups and spreads them over the scene's
 * duration, weighting by character count (a decent proxy for speech time).
 * Breaks early on sentence/clause punctuation for natural phrasing.
 */
export const buildCaptionGroups = (text: string, durationInFrames: number, leadIn = 4, tail = 10): Group[] => {
  const words = text.trim().split(/\s+/).filter(Boolean);
  const groups: string[][] = [];
  let cur: string[] = [];
  for (const w of words) {
    const len = cur.join(" ").length + w.length + 1;
    if (cur.length && (cur.length >= MAX_WORDS || len > MAX_CHARS)) {
      groups.push(cur);
      cur = [];
    }
    cur.push(w);
    if (/[.!?;:,—]$/.test(w)) {
      groups.push(cur);
      cur = [];
    }
  }
  if (cur.length) groups.push(cur);

  // Weight = characters + a pause bonus after punctuation.
  const weights = groups.map((g) => {
    const chars = g.join(" ").length + 2;
    const last = g[g.length - 1];
    return chars + (/[.!?]$/.test(last) ? 8 : /[,;:—]$/.test(last) ? 4 : 0);
  });
  const total = weights.reduce((a, b) => a + b, 0) || 1;
  const usable = Math.max(1, durationInFrames - leadIn - tail);
  let acc = leadIn;
  return groups.map((g, i) => {
    const len = (weights[i] / total) * usable;
    const start = Math.round(acc);
    acc += len;
    return { words: g, start, end: Math.round(acc) };
  });
};

/** High-contrast, word-grouped burned-in captions for vertical Shorts. */
export const CaptionOverlay: React.FC<{ text: string }> = ({ text }) => {
  const frame = useCurrentFrame();
  const { durationInFrames, width } = useVideoConfig();
  const groups = useMemo(() => buildCaptionGroups(text, durationInFrames), [text, durationInFrames]);
  const g = groups.find((x) => frame >= x.start && frame < x.end);
  if (!g) return null;

  const local = frame - g.start;
  const pop = Math.min(1, 0.5 + local / 6);
  const scale = 0.92 + 0.08 * pop;
  // Highlight the word currently being "spoken" within the group.
  const span = Math.max(1, g.end - g.start);
  const activeWord = Math.min(g.words.length - 1, Math.floor((local / span) * g.words.length));
  const maxW = width - SAFE.vertical.x * 2;
  const chars = g.words.join(" ").length;
  const fontSize = Math.max(56, Math.min(84, maxW / (Math.max(8, chars) * 0.62)));

  return (
    <AbsoluteFill
      style={{
        justifyContent: "flex-end",
        alignItems: "center",
        paddingBottom: SAFE.vertical.bottom + 40,
        paddingLeft: SAFE.vertical.x,
        paddingRight: SAFE.vertical.x,
        pointerEvents: "none",
      }}
    >
      <div
        style={{
          height: VERTICAL_CAPTION_BAND - 80,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          width: maxW,
        }}
      >
        <div
          style={{
            transform: `scale(${scale})`,
            opacity: pop,
            fontFamily: FONT_FAMILY,
            fontWeight: 900,
            fontSize,
            lineHeight: 1.12,
            textAlign: "center",
            color: "#FFFFFF",
            textTransform: "uppercase",
            letterSpacing: 0.5,
            padding: "14px 26px",
            borderRadius: 18,
            backgroundColor: "rgba(2, 6, 23, 0.92)",
            WebkitTextStroke: "2px #000",
            paintOrder: "stroke fill",
            overflowWrap: "anywhere",
            maxWidth: maxW,
            fontVariantNumeric: "tabular-nums",
          }}
        >
          {g.words.map((w, i) => (
            <span key={i} style={{ color: i === activeWord ? "#FACC15" : "#FFFFFF" }}>
              {w}
              {i < g.words.length - 1 ? " " : ""}
            </span>
          ))}
        </div>
      </div>
    </AbsoluteFill>
  );
};
