import React from "react";
import { AbsoluteFill, Audio, Series, staticFile } from "remotion";
import type { EpisodeProps } from "../types/episode";
import { sceneFrames, shortScenes } from "../types/episode";
import { getTheme } from "../theme";
import { SceneRenderer } from "../components/SceneRenderer";
import { CaptionOverlay } from "../components/CaptionOverlay";

/**
 * 9:16 Short sliced from `shorts_scene_range`. Components read the frame size
 * via useLayout() and switch to vertical framing automatically; captions are
 * burned in inside the bottom safe band.
 */
export const VerticalShort: React.FC<EpisodeProps> = (episode) => {
  const t = getTheme(episode.theme);
  const scenes = shortScenes(episode);
  return (
    <AbsoluteFill style={{ backgroundColor: t.background }}>
      <Series>
        {scenes.map((scene) => (
          <Series.Sequence key={scene.id} durationInFrames={sceneFrames(scene)} name={scene.id}>
            <SceneRenderer visual={scene.visual} t={t} />
            <CaptionOverlay text={scene.narration_text} />
            {scene.audio_file ? <Audio src={staticFile(scene.audio_file)} /> : null}
          </Series.Sequence>
        ))}
      </Series>
    </AbsoluteFill>
  );
};
