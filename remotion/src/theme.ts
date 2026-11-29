import type { ThemeName } from "./types/episode";

export interface ThemeTokens {
  name: ThemeName;
  background: string;
  surface: string;
  text: string;
  muted: string;
  accent: string;
  alert: string;
  grid: string;
  barMuted: string;
}

export const THEMES: Record<ThemeName, ThemeTokens> = {
  light: {
    name: "light",
    background: "#F8F9FA",
    surface: "#FFFFFF",
    text: "#0F172A",
    muted: "#475569",
    accent: "#2563EB",
    alert: "#DC2626",
    grid: "rgba(15, 23, 42, 0.08)",
    barMuted: "#CBD5E1",
  },
  dark: {
    name: "dark",
    background: "#0F172A",
    surface: "#1E293B",
    text: "#F8FAFC",
    muted: "#94A3B8",
    accent: "#3B82F6",
    alert: "#EF4444",
    grid: "rgba(248, 250, 252, 0.08)",
    barMuted: "#475569",
  },
};

export const getTheme = (name: ThemeName | undefined): ThemeTokens =>
  THEMES[name === "dark" ? "dark" : "light"];

export const FONT_FAMILY = "Arial, Helvetica, sans-serif";
export const TABULAR = { fontVariantNumeric: "tabular-nums" as const };

/** Safe zones, in px. */
export const SAFE = {
  landscape: { x: 80, top: 80, bottom: 80 },
  // 9:16: keep clear of Shorts/TikTok/Reels UI chrome.
  vertical: { x: 64, top: 180, bottom: 180 },
};

/** Height reserved for burned-in captions on vertical (inside bottom safe zone). */
export const VERTICAL_CAPTION_BAND = 300;

/** All primary animations must settle by this frame (~1.33 s at 30 fps). */
export const SETTLE_FRAMES = 40;

export const RADIUS = 20;
