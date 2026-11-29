import React from "react";
import type { Visual } from "../types/episode";
import { ThemeTokens } from "../theme";
import { TitleCard } from "./TitleCard";
import { LineChartScene } from "./LineChartScene";
import { BarComparisonScene } from "./BarComparisonScene";
import { MetricCalloutScene } from "./MetricCalloutScene";
import { BrollOverlayScene } from "./BrollOverlayScene";

export const SceneRenderer: React.FC<{ visual: Visual; t: ThemeTokens }> = ({ visual, t }) => {
  switch (visual.template) {
    case "title_card":
      return <TitleCard visual={visual} t={t} />;
    case "line_chart":
      return <LineChartScene visual={visual} t={t} />;
    case "bar_comparison":
      return <BarComparisonScene visual={visual} t={t} />;
    case "metric_callout":
      return <MetricCalloutScene visual={visual} t={t} />;
    case "broll_overlay":
      return <BrollOverlayScene visual={visual} t={t} />;
    default: {
      const never: never = visual;
      throw new Error(`Unknown visual template: ${JSON.stringify(never)}`);
    }
  }
};
