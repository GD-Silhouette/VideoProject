"""Pydantic models mirroring remotion/src/types/episode.ts.

Keep the two in lock-step: Remotion renders exactly what these models describe.

`Episode` is the on-disk / render contract.  `EpisodeDraft` is the narrower
shape we ask Claude to produce with Structured Outputs (no audio paths or
frame counts, which the pipeline fills in, plus a fact-check list for you).
"""

from __future__ import annotations

from typing import Annotated, List, Literal, Optional, Tuple, Union

from pydantic import BaseModel, ConfigDict, Field

FPS = 30
DEFAULT_SCENE_FRAMES = 150


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ── Visual templates ────────────────────────────────────────────────────────


class DataPoint(_Strict):
    label: str = Field(description="Short x-axis label, e.g. \"Q3 '24\" or \"2019\".")
    value: float


class BarItem(_Strict):
    label: str = Field(description="Category label (country, company, route). Keep under ~28 chars.")
    value: float
    highlight: bool = Field(description="True for the 1-2 bars the narration is about.")


class TitleCardVisual(_Strict):
    template: Literal["title_card"]
    kicker: str = Field(description="Small uppercase eyebrow, 2-5 words.")
    headline: str = Field(description="The big line on screen, max ~70 chars.")
    subtitle: str = Field(description="One supporting sentence, max ~110 chars.")
    source_label: str = Field(description="Footer label, e.g. series name or primary source.")


class LineChartVisual(_Strict):
    template: Literal["line_chart"]
    title: str
    subtitle: str = Field(description="Units and scope, e.g. 'USD per 40-ft container, weekly'.")
    unit_prefix: str = Field(description="e.g. '$' or ''.")
    unit_suffix: str = Field(description="e.g. '%', 'bn', ' mb/d' or ''.")
    points: List[DataPoint] = Field(description="4-16 points in chronological order.")
    highlight_index: Optional[int] = Field(description="Index into points to emphasise, or null.")
    callout_text: Optional[str] = Field(description="<= 60 chars annotation for the highlight, or null.")
    source: str


class BarComparisonVisual(_Strict):
    template: Literal["bar_comparison"]
    title: str
    subtitle: str
    unit_prefix: str
    unit_suffix: str
    items: List[BarItem] = Field(description="3-7 items, sorted in the order they should be read.")
    source: str


class MetricCalloutVisual(_Strict):
    template: Literal["metric_callout"]
    title: str = Field(description="What the number measures, max ~60 chars.")
    metric_value: float
    prefix: str = Field(description="e.g. '$', '+', ''.")
    suffix: str = Field(description="e.g. '%', 'T', ' days', ''.")
    decimals: int = Field(description="Decimal places to display, 0-2.")
    context_line: str = Field(description="One line of context that makes the number land, max ~90 chars.")
    source: str


class FallbackMetric(_Strict):
    title: str
    metric_value: float
    prefix: str
    suffix: str
    decimals: int = Field(description="Decimal places to display, 0-2.")
    context_line: str


class BrollOverlayVisual(_Strict):
    template: Literal["broll_overlay"]
    search_query: str = Field(
        description="2-3 concrete, filmable physical nouns for stock-footage search, e.g. 'container ship port'. "
        "No abstract concepts, no brand names."
    )
    fallback_query: str = Field(description="Broader 1-2 word filmable query, e.g. 'cargo ship'.")
    video_file: Optional[str] = Field(
        description="Always null when writing the script; the pipeline fills in the downloaded clip path."
    )
    kicker: str = Field(description="Short uppercase category tag, max 3 words.")
    headline: str = Field(description="Concise 4-8 word overlay headline.")
    stat_badge: Optional[str] = Field(description="Optional crisp metric pill, e.g. '$1.4T Trade Volume', or null.")
    source_label: str = Field(description="e.g. 'Source: World Bank / Pixabay'.")
    fallback_metric: FallbackMetric = Field(
        description="A real, sourced number for this beat; shown as a metric_callout if no stock clip is found."
    )


Visual = Annotated[
    Union[TitleCardVisual, LineChartVisual, BarComparisonVisual, MetricCalloutVisual, BrollOverlayVisual],
    Field(discriminator="template"),
]


# ── Episode (render contract) ───────────────────────────────────────────────


class Scene(_Strict):
    id: str
    narration_text: str
    audio_file: Optional[str] = None
    duration_in_frames: int = DEFAULT_SCENE_FRAMES
    visual: Visual


class Episode(_Strict):
    episode_title: str
    slug: str
    theme: Literal["light", "dark"] = "light"
    fps: Literal[30] = FPS
    shorts_scene_range: Tuple[int, int]
    scenes: List[Scene]


# ── LLM output shape ────────────────────────────────────────────────────────


class SceneDraft(_Strict):
    id: str = Field(description="scene_01, scene_02, ... in order.")
    narration_text: str = Field(description="Spoken narration for this beat: 40-85 words (15-35 s).")
    visual: Visual


class EpisodeDraft(_Strict):
    episode_title: str = Field(description="YouTube-ready title, max ~70 chars.")
    slug: str = Field(description="kebab-case slug for the episode.")
    shorts_scene_start: int = Field(description="0-based index of the first scene in the Short.")
    shorts_scene_end: int = Field(description="0-based inclusive index of the last scene in the Short.")
    scenes: List[SceneDraft]
    claims_to_verify: List[str] = Field(
        description="Every specific number/date/claim in the script that a human should fact-check before publishing, each with the source you relied on."
    )
