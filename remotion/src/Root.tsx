import React from "react";
import { CalculateMetadataFunction, Composition } from "remotion";
import { MainEpisode } from "./compositions/MainEpisode";
import { VerticalShort } from "./compositions/VerticalShort";
import type { EpisodeProps } from "./types/episode";
import { sceneFrames, shortScenes } from "./types/episode";
import samplePilot from "../../episodes/sample-pilot/episode.json";

const defaultProps = samplePilot as unknown as EpisodeProps;

const mainMetadata: CalculateMetadataFunction<EpisodeProps> = ({ props }) => ({
  durationInFrames: Math.max(1, props.scenes.reduce((sum, s) => sum + sceneFrames(s), 0)),
  fps: props.fps ?? 30,
  defaultOutName: `${props.slug}-main_16x9`,
});

const shortMetadata: CalculateMetadataFunction<EpisodeProps> = ({ props }) => ({
  durationInFrames: Math.max(1, shortScenes(props).reduce((sum, s) => sum + sceneFrames(s), 0)),
  fps: props.fps ?? 30,
  defaultOutName: `${props.slug}-short_9x16`,
});

export const RemotionRoot: React.FC = () => (
  <>
    <Composition
      id="MainEpisode"
      component={MainEpisode}
      width={1920}
      height={1080}
      fps={30}
      durationInFrames={150}
      defaultProps={defaultProps}
      calculateMetadata={mainMetadata}
    />
    <Composition
      id="VerticalShort"
      component={VerticalShort}
      width={1080}
      height={1920}
      fps={30}
      durationInFrames={150}
      defaultProps={defaultProps}
      calculateMetadata={shortMetadata}
    />
  </>
);
