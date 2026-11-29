/**
 * Shared episode schema. Mirrored 1:1 by pipeline/schemas.py (Pydantic).
 * If you change a field here, change it there too.
 */

export type ThemeName = "light" | "dark";

export interface DataPoint {
  label: string;
  value: number;
}

export interface BarItem {
  label: string;
  value: number;
  highlight: boolean;
}

export interface TitleCardVisual {
  template: "title_card";
  kicker: string;
  headline: string;
  subtitle: string;
  source_label: string;
}

export interface LineChartVisual {
  template: "line_chart";
  title: string;
  subtitle: string;
  unit_prefix: string;
  unit_suffix: string;
  points: DataPoint[];
  highlight_index: number | null;
  callout_text: string | null;
  source: string;
}

export interface BarComparisonVisual {
  template: "bar_comparison";
  title: string;
  subtitle: string;
  unit_prefix: string;
  unit_suffix: string;
  items: BarItem[];
  source: string;
}

export interface MetricCalloutVisual {
  template: "metric_callout";
  title: string;
  metric_value: number;
  prefix: string;
  suffix: string;
  decimals: number;
  context_line: string;
  source: string;
}

export interface FallbackMetric {
  title: string;
  metric_value: number;
  prefix: string;
  suffix: string;
  decimals: number;
  context_line: string;
}

export interface BrollOverlayVisual {
  template: "broll_overlay";
  /** 2-3 concrete, filmable nouns for stock search, e.g. "container ship port". */
  search_query: string;
  /** Broader 1-2 word query used if the primary search finds nothing usable. */
  fallback_query: string;
  /** Path relative to remotion/public/ (staticFile), filled in by the pipeline; null = not fetched. */
  video_file: string | null;
  kicker: string;
  headline: string;
  stat_badge: string | null;
  source_label: string;
  /** Rendered as a metric_callout whenever no stock clip is available. */
  fallback_metric: FallbackMetric;
}

export type Visual =
  | TitleCardVisual
  | LineChartVisual
  | BarComparisonVisual
  | MetricCalloutVisual
  | BrollOverlayVisual;

export type TemplateName = Visual["template"];

export interface Scene {
  id: string;
  narration_text: string;
  /** Path relative to remotion/public/ (for staticFile()), or null for silent dry-runs. */
  audio_file: string | null;
  duration_in_frames: number;
  visual: Visual;
}

export interface Episode {
  episode_title: string;
  slug: string;
  theme: ThemeName;
  fps: 30;
  /** Inclusive [start, end] scene indices used for the vertical Short. */
  shorts_scene_range: [number, number];
  scenes: Scene[];
}

/** Remotion props must be a Record<string, unknown>-compatible type. */
export type EpisodeProps = Episode & Record<string, unknown>;

export const DEFAULT_SCENE_FRAMES = 150;

export const sceneFrames = (s: Scene): number =>
  Math.max(1, Math.round(s.duration_in_frames || DEFAULT_SCENE_FRAMES));

export const shortScenes = (ep: Episode): Scene[] => {
  const n = ep.scenes.length;
  if (n === 0) return [];
  const [rawStart, rawEnd] = ep.shorts_scene_range ?? [0, n - 1];
  const start = Math.min(Math.max(0, rawStart), n - 1);
  const end = Math.min(Math.max(start, rawEnd), n - 1);
  return ep.scenes.slice(start, end + 1);
};
