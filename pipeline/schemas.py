"""Pydantic models mirroring remotion/src/types/episode.ts.

Keep the two in lock-step: Remotion renders exactly what these models describe.

`Episode` is the on-disk / render contract.  `LLMEpisodeDraft` is the flat,
union-free shape Claude fills via Structured Outputs; `draft_to_episode()`
converts it (no audio paths or frame counts yet, plus a fact-check list).
"""

from __future__ import annotations

import math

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


# ── LLM output shape (flat, union-free) ─────────────────────────────────────
#
# Anthropic Structured Outputs compiles the JSON schema into a grammar. The
# render contract above (a 5-way discriminated union plus nullable fields, each
# an `anyOf`) compiles too large ("The compiled grammar is too large"), so Claude
# fills this flat shape instead: no unions, no nullable fields, every field
# required. Fields a template doesn't use are left as "", 0, -1 or [].
# `draft_to_episode()` converts it deterministically into an `Episode`.

ChartPoint = DataPoint
TemplateName = Literal["title_card", "line_chart", "bar_comparison", "metric_callout", "broll_overlay"]
WORDS_PER_SECOND = 2.5  # ~150 wpm; used to estimate scene length before narration exists
BREATH_SECONDS = 0.35


class LLMSceneDraft(_Strict):
    id: str = Field(description="scene_01, scene_02, ... in order.")
    narration_text: str = Field(description="Spoken narration for this beat.")
    template: TemplateName
    kicker: str = Field(description="title_card / broll_overlay: short uppercase tag, max 3 words. Else \"\".")
    title: str = Field(description="Chart/metric title; title_card headline; broll_overlay: the fallback metric's title.")
    headline: str = Field(description="broll_overlay only: 4-8 word overlay headline. Else \"\".")
    subtitle: str = Field(description="line_chart / bar_comparison: units and scope; title_card: supporting line. Else \"\".")
    source: str = Field(description="Data source (organisation + dataset). Required on every scene.")
    unit_prefix: str = Field(description="e.g. '$' or ''. For metric_callout and broll_overlay this is the metric prefix.")
    unit_suffix: str = Field(description="e.g. '%', 'T', ' days' or ''.")
    points: List[ChartPoint] = Field(description="line_chart only: 4-16 chronological points. Else [].")
    highlight_index: int = Field(description="line_chart: index of the emphasised point, or -1 for none. Else -1.")
    callout_text: str = Field(description="line_chart: <= 60 char annotation for the highlighted point, or \"\".")
    items: List[BarItem] = Field(description="bar_comparison only: 3-7 items. Else [].")
    metric_value: float = Field(description="metric_callout value; broll_overlay fallback metric value. Else 0.")
    decimals: int = Field(description="metric_callout / broll_overlay fallback: decimal places 0-2. Else 0.")
    context_line: str = Field(description="metric_callout / broll_overlay fallback: one line of context, max ~90 chars. Else \"\".")
    search_query: str = Field(description="broll_overlay only: 2-3 concrete filmable nouns. Else \"\".")
    fallback_query: str = Field(description="broll_overlay only: broader 1-2 word filmable subject. Else \"\".")
    stat_badge: str = Field(description="broll_overlay only: short metric pill, or \"\" for none.")


class LLMEpisodeDraft(_Strict):
    episode_title: str = Field(description="YouTube-ready title, max ~70 chars.")
    slug: str = Field(description="kebab-case slug for the episode, max 60 chars.")
    theme: Literal["light", "dark"]
    shorts_start_index: int = Field(description="0-based index of the first scene in the vertical Short.")
    shorts_end_index: int = Field(description="0-based inclusive index of the last scene in the vertical Short.")
    scenes: List[LLMSceneDraft]
    claims_to_verify: List[str] = Field(
        description="Every specific number/date/claim in the script that a human should fact-check, each with its source."
    )


def estimate_frames(text: str) -> int:
    words = len(text.split())
    if words == 0:
        return DEFAULT_SCENE_FRAMES
    return max(DEFAULT_SCENE_FRAMES, math.ceil((words / WORDS_PER_SECOND + BREATH_SECONDS) * FPS))


def _opt(text: str) -> Optional[str]:
    text = (text or "").strip()
    return text or None


def _visual_from_draft(d: LLMSceneDraft) -> Visual:
    decimals = max(0, min(4, int(d.decimals)))
    if d.template == "title_card":
        return TitleCardVisual(
            template="title_card", kicker=d.kicker, headline=d.title or d.headline,
            subtitle=d.subtitle, source_label=d.source,
        )
    if d.template == "line_chart":
        hi = d.highlight_index if 0 <= d.highlight_index < len(d.points) else None
        return LineChartVisual(
            template="line_chart", title=d.title, subtitle=d.subtitle,
            unit_prefix=d.unit_prefix, unit_suffix=d.unit_suffix, points=list(d.points),
            highlight_index=hi, callout_text=_opt(d.callout_text), source=d.source,
        )
    if d.template == "bar_comparison":
        return BarComparisonVisual(
            template="bar_comparison", title=d.title, subtitle=d.subtitle,
            unit_prefix=d.unit_prefix, unit_suffix=d.unit_suffix, items=list(d.items), source=d.source,
        )
    if d.template == "metric_callout":
        return MetricCalloutVisual(
            template="metric_callout", title=d.title, metric_value=d.metric_value,
            prefix=d.unit_prefix, suffix=d.unit_suffix, decimals=decimals,
            context_line=d.context_line, source=d.source,
        )
    # broll_overlay
    source = d.source.strip()
    source_label = source if not source or source.lower().startswith("source") else f"Source: {source}"
    search = d.search_query.strip() or d.fallback_query.strip() or d.title
    fallback_q = d.fallback_query.strip() or " ".join(search.split()[-2:])
    return BrollOverlayVisual(
        template="broll_overlay", search_query=search, fallback_query=fallback_q, video_file=None,
        kicker=d.kicker, headline=d.headline or d.title, stat_badge=_opt(d.stat_badge),
        source_label=source_label,
        fallback_metric=FallbackMetric(
            title=d.title or d.headline, metric_value=d.metric_value, prefix=d.unit_prefix,
            suffix=d.unit_suffix, decimals=decimals, context_line=d.context_line,
        ),
    )


def draft_to_episode(
    draft: LLMEpisodeDraft, slug: Optional[str] = None, theme: Optional[str] = None
) -> Episode:
    """Deterministically map the flat LLM draft onto the discriminated-union Episode.

    Scene ids are renumbered scene_01.., durations are word-count estimates
    (replaced later by ffprobe), audio/video paths start empty.
    """
    scenes = [
        Scene(
            id=f"scene_{i:02d}",
            narration_text=d.narration_text.strip(),
            audio_file=None,
            duration_in_frames=estimate_frames(d.narration_text),
            visual=_visual_from_draft(d),
        )
        for i, d in enumerate(draft.scenes, start=1)
    ]
    n = len(scenes)
    start = min(max(0, draft.shorts_start_index), max(0, n - 1))
    end = min(max(start, draft.shorts_end_index), max(0, n - 1))
    return Episode(
        episode_title=draft.episode_title.strip(),
        slug=slug or draft.slug,
        theme=theme or draft.theme,  # type: ignore[arg-type]
        fps=FPS,
        shorts_scene_range=(start, end),
        scenes=scenes,
    )
