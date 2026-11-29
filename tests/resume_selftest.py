"""Offline test of the Windows resume hardening: --skip-tts audio re-discovery and B-roll file locks.

Usage:  .venv/bin/python tests/resume_selftest.py   (no API calls)
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import build_episode as be  # noqa: E402
import stock_fetcher as sf  # noqa: E402
from schemas import Episode  # noqa: E402

SLUG = "resume-selftest"
EP_DIR = ROOT / "episodes" / SLUG
PUB = ROOT / "remotion/public/episodes" / SLUG
tmp = Path(tempfile.mkdtemp())


def cleanup():
    for d in (EP_DIR, PUB):
        shutil.rmtree(d, ignore_errors=True)


def tone(path: Path, secs: float):
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency=440:duration={secs}",
                    "-c:a", "libmp3lame", str(path)], check=True)


def make_episode() -> Path:
    data = json.loads((ROOT / "episodes/sample-pilot/episode.json").read_text(encoding="utf-8"))
    data["slug"] = SLUG
    for s in data["scenes"]:
        s["audio_file"] = None
        s["duration_in_frames"] = 150
    EP_DIR.mkdir(parents=True, exist_ok=True)
    p = EP_DIR / "episode.json"
    p.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return p


def test_skip_tts_rediscovery():
    path = make_episode()
    ids = [s["id"] for s in json.loads(path.read_text())["scenes"]]
    tone(PUB / f"{ids[0]}.mp3", 4.0)                 # where TTS writes
    tone(PUB / "narration" / f"{ids[1]}.mp3", 6.0)   # narration/ subfolder
    data = json.loads(path.read_text())
    data["scenes"][2]["audio_file"] = f"episodes/{SLUG}/gone.mp3"   # stale path
    tone(PUB / f"{ids[2]}.mp3", 3.0)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    assert be.main(["--episode-json", str(path), "--skip-tts", "--skip-broll"]) == 0
    out = {s["id"]: s for s in json.loads(path.read_text())["scenes"]}
    import math
    for sid, rel in ((ids[0], f"episodes/{SLUG}/{ids[0]}.mp3"),
                     (ids[1], f"episodes/{SLUG}/narration/{ids[1]}.mp3"),
                     (ids[2], f"episodes/{SLUG}/{ids[2]}.mp3")):
        s = out[sid]
        assert s["audio_file"] == rel, (sid, s["audio_file"])
        secs = be.ffprobe_duration(ROOT / "remotion/public" / rel)
        assert s["duration_in_frames"] == math.ceil((secs + 0.35) * 30) != 150, s["duration_in_frames"]
    assert out[ids[3]]["audio_file"] is None    # nothing on disk -> stays silent
    print("1. --skip-tts re-finds audio (root, narration/, stale path) and locks frames with ffprobe")


def test_broll_locks():
    clip = tmp / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=30:duration=25",
                    "-pix_fmt", "yuv420p", str(clip)], check=True)
    body = clip.read_bytes()
    cdn_hits = {"n": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        if "pixabay.com/api" in str(req.url):
            return httpx.Response(200, json={"hits": [{"id": 9, "pageURL": "p", "duration": 25, "user": "u",
                                                       "videos": {"large": {"url": "https://cdn/9", "width": 1920, "height": 1080, "size": 1000}}}]})
        cdn_hits["n"] += 1
        return httpx.Response(200, content=body)

    ep = Episode.model_validate_json((ROOT / "episodes/sample-pilot/episode.json").read_text(encoding="utf-8"))
    ep.slug = SLUG
    f = sf.StockFetcher(SLUG, "key", log=print, client=httpx.Client(transport=httpx.MockTransport(handler)), cache_dir=tmp / "cache")
    f.broll_dir.mkdir(parents=True, exist_ok=True)
    leftover = f.broll_dir / "scene_05_1234.part"
    leftover.write_bytes(b"junk")

    # Simulate Windows Defender holding the new file for the first 3 os.replace attempts.
    real_replace, fails = os.replace, {"n": 0}
    def flaky_replace(a, b):
        if fails["n"] < 3:
            fails["n"] += 1
            raise PermissionError(32, "The process cannot access the file because it is being used by another process")
        return real_replace(a, b)
    sf.os.replace = flaky_replace
    try:
        stats = f.process_episode(ep)
    finally:
        sf.os.replace = real_replace
    assert stats["fetched"] == 1 and fails["n"] == 3, (stats, fails)
    assert not leftover.exists() and not list(f.broll_dir.glob("*.part"))
    print("2. WinError 32 retried 3x then succeeded; leftover .part swept; temp name unique")

    # Interrupted run: episode.json lost the path but broll/<id>.mp4 is on disk -> reuse, no download.
    broll = next(s for s in ep.scenes if s.visual.template == "broll_overlay")
    broll.visual.video_file = None
    before = cdn_hits["n"]
    stats = sf.StockFetcher(SLUG, "key", log=print, client=httpx.Client(transport=httpx.MockTransport(handler)),
                            cache_dir=tmp / "cache").process_episode(ep)
    assert stats["kept"] == 1 and cdn_hits["n"] == before and broll.visual.video_file
    print("3. existing scene clip that passes ffprobe is reused without re-downloading")


if __name__ == "__main__":
    cleanup()
    try:
        test_skip_tts_rediscovery()
        test_broll_locks()
    finally:
        cleanup(); shutil.rmtree(tmp, ignore_errors=True)
    print("ALL RESUME CHECKS PASSED")
