import React from "react";
import { AbsoluteFill, Audio, Series, staticFile } from "remotion";
import type { EpisodeProps } from "../types/episode";
import { sceneFrames } from "../types/episode";
import { getTheme } from "../theme";
import { SceneRenderer } from "../components/SceneRenderer";

/** 16:9 long-form episode: every scene in order, each with its own narration clip. */
export const MainEpisode: React.FC<EpisodeProps> = (episode) => {
  const t = getTheme(episode.theme);
  return (
    <AbsoluteFill style={{ backgroundColor: t.background }}>
      <Series>
        {episode.scenes.map((scene) => (
          <Series.Sequence key={scene.id} durationInFrames={sceneFrames(scene)} name={scene.id}>
            <SceneRenderer visual={scene.visual} t={t} />
            {scene.audio_file ? <Audio src={staticFile(scene.audio_file)} /> : null}
          </Series.Sequence>
        ))}
      </Series>
    </AbsoluteFill>
  );
};
