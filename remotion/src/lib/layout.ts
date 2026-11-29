import { useVideoConfig } from "remotion";
import { SAFE, VERTICAL_CAPTION_BAND } from "../theme";

export interface Layout {
  isVertical: boolean;
  width: number;
  height: number;
  padX: number;
  padTop: number;
  padBottom: number;
  /** Usable content box after safe zones (and caption band on vertical). */
  contentWidth: number;
  contentHeight: number;
  /** Multiplier for type sizes relative to the 1920x1080 design. */
  typeScale: number;
}

export const useLayout = (): Layout => {
  const { width, height } = useVideoConfig();
  const isVertical = height > width;
  const safe = isVertical ? SAFE.vertical : SAFE.landscape;
  const padBottom = isVertical ? safe.bottom + VERTICAL_CAPTION_BAND : safe.bottom;
  const padTop = safe.top;
  const padX = safe.x;
  return {
    isVertical,
    width,
    height,
    padX,
    padTop,
    padBottom,
    contentWidth: width - padX * 2,
    contentHeight: height - padTop - padBottom,
    typeScale: isVertical ? 1.0 : 1.0,
  };
};
