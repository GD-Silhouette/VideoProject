#!/usr/bin/env python3
"""Data-explainer video engine: topic brief -> narrated, rendered MP4s.

Pipeline:  Claude (script + visual JSON)  ->  ElevenLabs TTS (or your own
recordings)  ->  ffprobe durations  ->  episode.json  ->  Remotion render.

Examples
--------
  # Script only (Claude API), estimated timings, no TTS, no render:
  python pipeline/build_episode.py --topic "Why Global Shipping Choke Points Are Driving Inflation" --dry-run

  # Everything: script, narration, timing, MainEpisode + VerticalShort MP4s:
  python pipeline/build_episode.py --topic "..." --data-file notes.txt --render

  # Re-render from existing episode.json + MP3s (no Claude or ElevenLabs spend):
  python pipeline/build_episode.py --topic "..." --skip-tts
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional, Tuple

from dotenv import load_dotenv
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prompts import SYSTEM_PROMPT, build_user_prompt  # noqa: E402
from schemas import (  # noqa: E402
    FPS,
    Episode,
    LLMEpisodeDraft,
    draft_to_episode,
)

ROOT = Path(__file__).resolve().parent.parent
REMOTION_DIR = ROOT / "remotion"
EPISODES_DIR = ROOT / "episodes"
PUBLIC_EPISODES_DIR = REMOTION_DIR / "public" / "episodes"

DEFAULT_CLAUDE_MODEL = "claude-sonnet-5-5"
DEFAULT_TTS_MODEL = "eleven_v4"
TTS_OUTPUT_FORMAT = "mp3_44100_128"
BREATH_SECONDS = 0.35
WORDS_PER_SECOND = 2.5  # ~150 wpm, used only for dry-run estimates
SHORT_MIN_S, SHORT_MAX_S = 40.0, 60.0
AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".aac", ".flac")


class PipelineError(RuntimeError):
    pass


def log(msg: str) -> None:
    print(f"[engine] {msg}", flush=True)


# ── helpers ────────────────────────────────────────────────────────────────


def slugify(text: str, max_len: int = 60) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return (s[:max_len].rstrip("-")) or "episode"


def frames_from_seconds(duration_sec: float) -> int:
    return math.ceil((duration_sec + BREATH_SECONDS) * FPS)


def require_binary(name: str, hint: str) -> str:
    path = shutil.which(name)
    if not path:
        raise PipelineError(f"`{name}` was not found on PATH. {hint}")
    return path


def ffprobe_duration(path: Path) -> float:
    out = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    try:
        return float(out)
    except ValueError as e:
        raise PipelineError(f"ffprobe returned no duration for {path}: {out!r}") from e


def write_episode(ep: Episode) -> Tuple[Path, Path]:
    """Save episode.json to episodes/<slug>/ and remotion/public/episodes/<slug>/."""
    data = ep.model_dump(mode="json")
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    paths = (EPISODES_DIR / ep.slug / "episode.json", PUBLIC_EPISODES_DIR / ep.slug / "episode.json")
    for p in paths:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return paths


def short_seconds(ep: Episode, start: int, end: int) -> float:
    return sum(s.duration_in_frames for s in ep.scenes[start : end + 1]) / FPS


def fit_shorts_range(ep: Episode, preferred: Tuple[int, int]) -> Tuple[int, int]:
    """Keep the model's pick if it lands in 40-60 s; otherwise choose the
    contiguous window closest to it that does (or the closest to 50 s)."""
    n = len(ep.scenes)
    if n == 0:
        return (0, 0)
    a = min(max(0, preferred[0]), n - 1)
    b = min(max(a, preferred[1]), n - 1)
    if SHORT_MIN_S <= short_seconds(ep, a, b) <= SHORT_MAX_S:
        return (a, b)
    best: Optional[Tuple[float, Tuple[int, int]]] = None
    for i in range(n):
        for j in range(i, n):
            secs = short_seconds(ep, i, j)
            if secs > SHORT_MAX_S + 30:
                break
            in_range = SHORT_MIN_S <= secs <= SHORT_MAX_S
            dist = abs(i - a) + abs(j - b)
            score = (0 if in_range else 1000 + abs(secs - 50)) + dist * 2 + (5 if i == 0 else 0)
            if best is None or score < best[0]:
                best = (score, (i, j))
    assert best is not None
    if best[1] != (a, b):
        log(
            f"Shorts range {a}-{b} runs {short_seconds(ep, a, b):.1f}s; "
            f"using {best[1][0]}-{best[1][1]} ({short_seconds(ep, *best[1]):.1f}s) instead."
        )
    return best[1]


def lint_episode(ep: Episode) -> List[str]:
    """Non-fatal editorial checks, printed as warnings."""
    warnings = []
    total = sum(s.duration_in_frames for s in ep.scenes) / FPS
    if not 8 * 60 <= total <= 12 * 60:
        warnings.append(f"Main episode runs {total / 60:.1f} min (target 8-12).")
    for prev, cur in zip(ep.scenes, ep.scenes[1:]):
        if prev.visual.template == cur.visual.template:
            warnings.append(f"{prev.id} and {cur.id} both use '{cur.visual.template}'.")
    for s in ep.scenes:
        secs = s.duration_in_frames / FPS
        if not 12 <= secs <= 40:
            warnings.append(f"{s.id} runs {secs:.1f}s (target 15-35s).")
        v = s.visual
        if v.template == "line_chart":
            if v.highlight_index is not None and not 0 <= v.highlight_index < len(v.points):
                warnings.append(f"{s.id}: highlight_index {v.highlight_index} is out of range; cleared.")
                v.highlight_index = None
            if len(v.points) < 2:
                warnings.append(f"{s.id}: line chart has fewer than 2 points.")
        if v.template == "bar_comparison" and not v.items:
            warnings.append(f"{s.id}: bar chart has no items.")
        if v.template == "metric_callout":
            v.decimals = max(0, min(4, v.decimals))
        if v.template == "broll_overlay":
            v.fallback_metric.decimals = max(0, min(4, v.fallback_metric.decimals))
    if ep.scenes:
        share = sum(s.visual.template == "broll_overlay" for s in ep.scenes) / len(ep.scenes)
        if share and not 0.2 <= share <= 0.3:
            warnings.append(f"B-roll scenes are {share:.0%} of the episode (target 20-30%).")
    a, b = ep.shorts_scene_range
    secs = short_seconds(ep, a, b)
    if not SHORT_MIN_S <= secs <= SHORT_MAX_S:
        warnings.append(f"Short (scenes {a}-{b}) runs {secs:.1f}s (target 40-60).")
    return warnings


# ── step 1: Claude script + visuals ────────────────────────────────────────


def generate_draft(topic: str, notes: Optional[str], model: str) -> LLMEpisodeDraft:
    import anthropic

    try:
        # Credentials: ANTHROPIC_API_KEY, else the profile saved by `ant auth login`.
        client = anthropic.Anthropic()
    except anthropic.AnthropicError as e:
        raise PipelineError(
            "No Anthropic credentials found. Either run `ant auth login` once on this machine, "
            "or put ANTHROPIC_API_KEY in .env."
        ) from e
    log(f"Writing script with {model} (structured output, streaming)...")
    try:
        with client.beta.messages.stream(
            model=model,
            max_tokens=64000,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": build_user_prompt(topic, notes)}],
            # Flat, union-free Pydantic model -> JSON schema via the SDK's transform_schema,
            # sent as output_config.format (the full Episode union compiles too large).
            output_format=LLMEpisodeDraft,
            thinking={"type": "adaptive"},
            output_config={"effort": "high"},
            # If a safety classifier declines, the server retries on a fallback model.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        ) as stream:
            message = stream.get_final_message()
    except anthropic.AuthenticationError as e:
        raise PipelineError("Anthropic rejected the credentials. Check ANTHROPIC_API_KEY in .env or re-run `ant auth login`.") from e
    except anthropic.NotFoundError as e:
        raise PipelineError(f"Model '{model}' was not found for this API key: {e}") from e
    except anthropic.RateLimitError as e:
        raise PipelineError(f"Anthropic rate limit hit; retry shortly. {e}") from e
    except anthropic.APIStatusError as e:
        raise PipelineError(f"Anthropic API error {e.status_code}: {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise PipelineError(f"Could not reach the Anthropic API: {e}") from e

    if message.stop_reason == "refusal":
        details = getattr(message, "stop_details", None)
        raise PipelineError(f"Claude declined this topic (refusal). Details: {details}")
    if message.stop_reason == "max_tokens":
        raise PipelineError("Script hit max_tokens before finishing; try a narrower topic.")

    usage = message.usage
    log(f"Claude done: {usage.input_tokens} in / {usage.output_tokens} out tokens.")
    draft = message.parsed_output
    if draft is None:
        text = "".join(b.text for b in message.content if b.type == "text")
        draft = LLMEpisodeDraft.model_validate_json(text)
    return draft


def finalize_draft(draft: LLMEpisodeDraft, slug: str, theme: str) -> Episode:
    ep = draft_to_episode(draft, slug=slug, theme=theme)
    ep.shorts_scene_range = fit_shorts_range(ep, ep.shorts_scene_range)
    return ep


def write_research_notes(ep: Episode, draft: LLMEpisodeDraft, topic: str) -> Path:
    p = EPISODES_DIR / ep.slug / "claims_to_verify.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"# Fact-check list: {ep.episode_title}", "", f"Topic brief: {topic}", ""]
    lines += [f"- [ ] {c}" for c in draft.claims_to_verify] or ["- (none listed)"]
    lines += ["", "## Narration", ""]
    for s in ep.scenes:
        extra = ""
        if s.visual.template == "broll_overlay":
            extra = f" · footage: '{s.visual.search_query}' / '{s.visual.fallback_query}'"
        lines += [f"**{s.id}** ({s.visual.template}{extra})", "", s.narration_text, ""]
    p.write_text("\n".join(lines), encoding="utf-8")
    return p


# ── step 2: narration audio ────────────────────────────────────────────────


def _tts_fingerprint(text: str, model_id: str, voice_id: str) -> str:
    return hashlib.sha256(f"{model_id}|{voice_id}|{text.strip()}".encode("utf-8")).hexdigest()[:16]


def synthesize_tts(ep: Episode, model_id: str, force: bool = False) -> None:
    """One MP3 per scene. Scenes whose narration, voice and model are unchanged since
    the last run keep their existing MP3 (no ElevenLabs characters spent)."""
    from elevenlabs import DialogueInput
    from elevenlabs.client import ElevenLabs
    from elevenlabs.core import ApiError

    api_key = os.environ.get("ELEVENLABS_API_KEY")
    voice_id = os.environ.get("ELEVENLABS_VOICE_ID")
    if not api_key or not voice_id:
        raise PipelineError("Set ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID in .env (or use --narration-dir).")

    client = ElevenLabs(api_key=api_key)
    out_dir = PUBLIC_EPISODES_DIR / ep.slug
    out_dir.mkdir(parents=True, exist_ok=True)
    uses_dialogue_api = model_id.startswith("eleven_v4")
    log(
        f"Synthesizing {len(ep.scenes)} clips with {model_id} via "
        f"{'Text to Dialogue' if uses_dialogue_api else 'Text to Speech'} API..."
    )

    tts_manifest_path = out_dir / "tts_manifest.json"
    try:
        tts_manifest = json.loads(tts_manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        tts_manifest = {}
    reused = 0

    for i, scene in enumerate(ep.scenes):
        fp = _tts_fingerprint(scene.narration_text, model_id, voice_id)
        path = out_dir / f"{scene.id}.mp3"
        if not force and path.exists() and tts_manifest.get(scene.id) == fp:
            scene.audio_file = f"episodes/{ep.slug}/{scene.id}.mp3"
            reused += 1
            log(f"  {scene.id}.mp3 unchanged, reused")
            continue
        prev_text = ep.scenes[i - 1].narration_text if i > 0 else None
        next_text = ep.scenes[i + 1].narration_text if i + 1 < len(ep.scenes) else None
        try:
            if uses_dialogue_api:
                # Eleven v4 is served through the Text to Dialogue endpoint. Its
                # continuity fields are `previous_text` / `future_text`, max 100 chars.
                audio = client.text_to_dialogue.convert(
                    inputs=[DialogueInput(text=scene.narration_text, voice_id=voice_id)],
                    model_id=model_id,
                    output_format=TTS_OUTPUT_FORMAT,
                    previous_text=prev_text[-100:] if prev_text else None,
                    future_text=next_text[:100] if next_text else None,
                )
            else:
                audio = client.text_to_speech.convert(
                    voice_id,
                    text=scene.narration_text,
                    model_id=model_id,
                    output_format=TTS_OUTPUT_FORMAT,
                    previous_text=prev_text,
                    next_text=next_text,
                )
            with open(path, "wb") as f:
                for chunk in audio:
                    if chunk:
                        f.write(chunk)
        except ApiError as e:
            tts_manifest_path.write_text(json.dumps(tts_manifest, indent=2), encoding="utf-8")
            raise PipelineError(f"ElevenLabs failed on {scene.id}: {e.status_code} {e.body}") from e
        scene.audio_file = f"episodes/{ep.slug}/{scene.id}.mp3"
        tts_manifest[scene.id] = fp
        tts_manifest_path.write_text(json.dumps(tts_manifest, indent=2), encoding="utf-8")
        log(f"  {scene.id}.mp3 written ({len(scene.narration_text)} chars)")
    if reused:
        log(f"Reused {reused} unchanged narration clip(s).")


def import_narration(ep: Episode, narration_dir: Path) -> None:
    """Use your own recordings: <narration_dir>/<scene_id>.(mp3|wav|m4a|...)."""
    out_dir = PUBLIC_EPISODES_DIR / ep.slug
    out_dir.mkdir(parents=True, exist_ok=True)
    missing = []
    for scene in ep.scenes:
        src = next((narration_dir / f"{scene.id}{ext}" for ext in AUDIO_EXTS
                    if (narration_dir / f"{scene.id}{ext}").exists()), None)
        if src is None:
            missing.append(scene.id)
            continue
        dst = out_dir / src.name
        shutil.copy2(src, dst)
        scene.audio_file = f"episodes/{ep.slug}/{src.name}"
    if missing:
        raise PipelineError(f"No recording found in {narration_dir} for: {', '.join(missing)}")
    log(f"Imported {len(ep.scenes)} narration files from {narration_dir}")


def find_scene_audio(ep: Episode, scene, narration_dir: Optional[Path] = None) -> Optional[str]:
    """Locate a scene's narration on disk; returns a path relative to remotion/public, or None.

    Order: the audio_file already in episode.json, then remotion/public/episodes/<slug>/narration/,
    then remotion/public/episodes/<slug>/ (where TTS writes), then --narration-dir (copied in).
    """
    public = REMOTION_DIR / "public"
    if scene.audio_file and (public / scene.audio_file).is_file():
        return scene.audio_file
    ep_dir = PUBLIC_EPISODES_DIR / ep.slug
    for folder, rel_prefix in ((ep_dir / "narration", f"episodes/{ep.slug}/narration"),
                               (ep_dir, f"episodes/{ep.slug}")):
        for ext in AUDIO_EXTS:
            if (folder / f"{scene.id}{ext}").is_file():
                return f"{rel_prefix}/{scene.id}{ext}"
    if narration_dir:
        for ext in AUDIO_EXTS:
            src = narration_dir / f"{scene.id}{ext}"
            if src.is_file():
                ep_dir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, ep_dir / src.name)
                return f"episodes/{ep.slug}/{src.name}"
    return None


def apply_audio_durations(ep: Episode, narration_dir: Optional[Path] = None) -> None:
    """Attach each scene's narration (re-discovering it on disk if needed) and lock timing with ffprobe."""
    require_binary("ffprobe", "Install FFmpeg (it ships ffprobe): https://ffmpeg.org/download.html")
    silent = []
    for scene in ep.scenes:
        found = find_scene_audio(ep, scene, narration_dir)
        if not found:
            if scene.audio_file:
                log(f"  warning: {scene.id}: {scene.audio_file} is missing on disk")
            scene.audio_file = None
            silent.append(scene.id)
            log(f"  {scene.id}: no audio found, keeping {scene.duration_in_frames} frames (silent)")
            continue
        if found != scene.audio_file:
            log(f"  {scene.id}: found {found}")
        scene.audio_file = found
        secs = ffprobe_duration(REMOTION_DIR / "public" / found)
        scene.duration_in_frames = frames_from_seconds(secs)
        log(f"  {scene.id}: {secs:.2f}s -> {scene.duration_in_frames} frames")
    if silent:
        log(f"warning: {len(silent)} scene(s) have no narration: {', '.join(silent)}")


# ── step 3: stock B-roll ─────────────────────────────────────────────────


def source_broll(ep: Episode) -> None:
    from stock_fetcher import StockFetcher

    if not any(s.visual.template == "broll_overlay" for s in ep.scenes):
        return
    require_binary("ffprobe", "Install FFmpeg (it ships ffprobe): https://ffmpeg.org/download.html")
    fetcher = StockFetcher(
        ep.slug,
        os.environ.get("PIXABAY_API_KEY"),
        os.environ.get("PEXELS_API_KEY"),
        log=log,
    )
    if not fetcher.has_any_provider:
        log("warning: PIXABAY_API_KEY / PEXELS_API_KEY not set; B-roll scenes will use their fallback metric.")
    log("Sourcing stock B-roll...")
    originals = {s.id: s.visual for s in ep.scenes if s.visual.template == "broll_overlay"}
    stats = fetcher.process_episode(ep)
    # Keep the script's broll_overlay scenes intact in episode.json (no lossy rewrite of
    # your edits): a scene with no clip stays broll_overlay with video_file=null, which
    # Remotion renders as the same fallback metric card, and a later run can retry.
    for scene in ep.scenes:
        if scene.id in originals and scene.visual.template != "broll_overlay":
            originals[scene.id].video_file = None
            scene.visual = originals[scene.id]
    log(f"B-roll: {stats['fetched']} fetched, {stats['kept']} kept, {stats['fallback']} fell back to metric_callout.")


# ── step 4: render ─────────────────────────────────────────────────────────


def render(ep: Episode, props_path: Path) -> List[Path]:
    npx = require_binary("npx", "Install Node.js 18+ (https://nodejs.org), then run `npm install` in remotion/.")
    if not (REMOTION_DIR / "node_modules").exists():
        raise PipelineError("remotion/node_modules is missing. Run `cd remotion && npm install` first.")
    out_dir = EPISODES_DIR / ep.slug
    out_dir.mkdir(parents=True, exist_ok=True)
    extra = []
    browser = os.environ.get("REMOTION_BROWSER_EXECUTABLE")
    if browser:
        extra.append(f"--browser-executable={browser}")
    concurrency = os.environ.get("REMOTION_CONCURRENCY")
    if concurrency:
        extra.append(f"--concurrency={concurrency}")

    outputs = []
    for comp, name in (("MainEpisode", "main_16x9.mp4"), ("VerticalShort", "short_9x16.mp4")):
        out = out_dir / name
        cmd = [npx, "remotion", "render", comp, str(out), f"--props={props_path}", *extra]
        log(f"Rendering {comp} -> {out.relative_to(ROOT)}")
        result = subprocess.run(cmd, cwd=REMOTION_DIR)
        if result.returncode != 0:
            raise PipelineError(f"Remotion render of {comp} failed (exit {result.returncode}).")
        outputs.append(out)
    return outputs


# ── CLI ────────────────────────────────────────────────────────────────────


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="build_episode.py",
        description="Topic brief -> Claude script + visual JSON -> narration -> ffprobe timing -> Remotion MP4s.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Modes:\n"
            "  --topic T            new script from Claude, then TTS + timing + B-roll (add --render for MP4s)\n"
            "  --episode-json F     build from an existing episode.json (no Claude call; edits kept)\n"
            "  --topic T --skip-llm same, using episodes/<slug>/episode.json\n"
            "  (default)   script + TTS + timing, writes episode.json, no render\n"
            "  --dry-run   script only, estimated timings; no TTS, no render\n"
            "  --render    full pipeline including both MP4 renders\n"
            "  --skip-tts  reuse existing episode.json + audio, re-measure, re-render\n"
            "  --skip-broll  no stock-footage API calls; keep existing B-roll clips\n"
        ),
    )
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--topic", help="Topic brief: Claude writes a brand-new script (e.g. \"Why Global Shipping Choke Points Are Driving Inflation\").")
    source.add_argument("--episode-json", type=Path, help="Existing episode.json to build from (e.g. episodes/ai-power-grid/episode.json). Skips Claude entirely; your edits are kept.")
    p.add_argument("--data-file", type=Path, help="Optional notes/statistics file the script must be grounded in.")
    p.add_argument("--theme", choices=["light", "dark"], default=None, help="Visual theme (default: light for new scripts; the JSON's own theme with --episode-json).")
    p.add_argument("--skip-llm", action="store_true", help="With --topic: load episodes/<slug>/episode.json instead of calling Claude (same as --episode-json on that file).")
    p.add_argument("--slug", help="Episode slug (default: derived from --topic).")
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Generate episode.json via Claude with estimated frame counts; skip TTS and rendering.")
    mode.add_argument("--skip-tts", action="store_true", help="Reuse existing episode.json and audio files; re-measure with ffprobe and re-render.")
    p.add_argument("--render", action="store_true", help="Run the full pipeline including `npx remotion render` for MainEpisode and VerticalShort.")
    p.add_argument("--skip-broll", action="store_true", help="Don't query stock APIs; keep existing B-roll paths (e.g. after swapping a clip by hand).")
    p.add_argument("--force-tts", action="store_true", help="Re-synthesize every narration clip, even unchanged ones.")
    p.add_argument("--narration-dir", type=Path, help="Use your own recordings (<scene_id>.mp3/.wav) instead of ElevenLabs.")
    p.add_argument("--model", default=os.environ.get("ANTHROPIC_MODEL", DEFAULT_CLAUDE_MODEL), help=f"Claude model (default: {DEFAULT_CLAUDE_MODEL}).")
    p.add_argument("--tts-model", default=os.environ.get("ELEVENLABS_MODEL_ID", DEFAULT_TTS_MODEL), help=f"ElevenLabs model id (default: {DEFAULT_TTS_MODEL}).")
    args = p.parse_args(argv)
    if args.episode_json is not None:
        if not args.episode_json.is_file():
            p.error(f"--episode-json not found: {args.episode_json}")
        if args.dry_run:
            p.error("--dry-run writes a new script with Claude; it can't be combined with --episode-json.")
        if args.data_file:
            p.error("--data-file is only used when Claude writes a script (--topic).")
    if args.skip_llm and args.dry_run:
        p.error("--skip-llm loads an existing script, so there is nothing for --dry-run to do.")
    if args.dry_run and args.render:
        p.error("--dry-run skips rendering; drop --render, or drop --dry-run.")
    if args.data_file and not args.data_file.exists():
        p.error(f"--data-file not found: {args.data_file}")
    if args.narration_dir and not args.narration_dir.is_dir():
        p.error(f"--narration-dir is not a directory: {args.narration_dir}")
    return args


def load_episode_file(path: Path) -> Episode:
    try:
        return Episode.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError as e:
        raise PipelineError(f"{path} does not match the Episode schema:\n{e}") from e


def produce_media(ep: Episode, args: argparse.Namespace) -> None:
    """Narration -> ffprobe timing -> B-roll, for an episode whose script is settled."""
    if args.skip_tts:
        log(f"--skip-tts: looking for existing narration for '{ep.slug}' and re-timing it...")
    elif args.narration_dir:
        import_narration(ep, args.narration_dir)
    else:
        synthesize_tts(ep, args.tts_model, force=args.force_tts)
    apply_audio_durations(ep, args.narration_dir if args.skip_tts else None)
    if args.skip_broll:
        log("--skip-broll: keeping existing B-roll paths, no stock API calls.")
    else:
        source_broll(ep)
    ep.shorts_scene_range = fit_shorts_range(ep, ep.shorts_scene_range)


def main(argv: Optional[List[str]] = None) -> int:
    load_dotenv(ROOT / ".env")
    args = parse_args(argv)
    extra_json_target: Optional[Path] = None

    try:
        # ── where the script comes from ──
        if args.episode_json is not None:
            ep = load_episode_file(args.episode_json)
            if args.slug:
                ep.slug = args.slug
            extra_json_target = args.episode_json.resolve()
            log(f"Loaded {args.episode_json} ('{ep.slug}', {len(ep.scenes)} scenes). No Claude call.")
            from_existing = True
        elif args.skip_llm or args.skip_tts:
            slug = args.slug or slugify(args.topic)
            path = EPISODES_DIR / slug / "episode.json"
            if not path.exists():
                raise PipelineError(
                    f"{path.relative_to(ROOT)} doesn't exist yet. Run with --topic (and --dry-run) first, "
                    "or pass --episode-json with the right file."
                )
            ep = load_episode_file(path)
            log(f"Loaded {path.relative_to(ROOT)} ({len(ep.scenes)} scenes). No Claude call.")
            from_existing = True
        else:
            from_existing = False
            slug = args.slug or slugify(args.topic)
            if not os.environ.get("ANTHROPIC_API_KEY"):
                os.environ.pop("ANTHROPIC_API_KEY", None)  # an empty value would shadow `ant` login
                log("ANTHROPIC_API_KEY not set; using your `ant auth login` profile if there is one.")
            notes = args.data_file.read_text(encoding="utf-8") if args.data_file else None
            draft = generate_draft(args.topic, notes, args.model)
            ep = finalize_draft(draft, slug, args.theme or "light")
            notes_path = write_research_notes(ep, draft, args.topic)
            log(f"Fact-check list: {notes_path.relative_to(ROOT)}")

        if from_existing and args.theme:
            ep.theme = args.theme

        # ── media ──
        if args.dry_run:
            log("Dry run: B-roll not sourced yet; broll scenes preview with their fallback metric.")
        else:
            produce_media(ep, args)

        for w in lint_episode(ep):
            log(f"warning: {w}")
        main_json, public_json = write_episode(ep)
        if extra_json_target and extra_json_target not in (main_json.resolve(), public_json.resolve()):
            extra_json_target.write_text(main_json.read_text(encoding="utf-8"), encoding="utf-8")
            log(f"  also updated {args.episode_json}")
        total = sum(s.duration_in_frames for s in ep.scenes) / FPS
        a, b = ep.shorts_scene_range
        log(
            f"episode.json saved ({len(ep.scenes)} scenes, main {total / 60:.1f} min, "
            f"short scenes {a}-{b} = {short_seconds(ep, a, b):.1f}s)."
        )
        log(f"  {main_json.relative_to(ROOT)}\n         {public_json.relative_to(ROOT)}")

        # Legacy shortcut: `--topic ... --skip-tts` always re-renders.
        if args.render or (args.skip_tts and args.topic and args.episode_json is None):
            for out in render(ep, public_json):
                log(f"Done: {out.relative_to(ROOT)}")
        elif args.dry_run:
            log("Dry run complete. Preview with: cd remotion && npx remotion studio")
    except PipelineError as e:
        print(f"[engine] error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
