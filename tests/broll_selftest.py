"""Offline B-roll self-test: mocked Pixabay API + CDN, real QC/download/manifest/fallback logic.

Usage:  .venv/bin/python tests/broll_selftest.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import stock_fetcher as sf  # noqa: E402
from schemas import Episode  # noqa: E402

SLUG = "broll-selftest"
tmp = Path(tempfile.mkdtemp())
clip = tmp / "clip.mp4"
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=1920x1080:rate=30:duration=25",
                "-pix_fmt", "yuv420p", str(clip)], check=True)
CLIP_BYTES = clip.read_bytes()
calls = {"api": 0, "cdn": 0, "queries": []}


def rend(w, h, url):
    return {"url": url, "width": w, "height": h, "size": 1000, "thumbnail": ""}


def hits_for(q):
    if q == "container ship port":
        return [
            {"id": 1, "pageURL": "p1", "duration": 8, "user": "short", "videos": {"large": rend(3840, 2160, "https://cdn/1L"), "medium": rend(1920, 1080, "https://cdn/1M")}},
            {"id": 2, "pageURL": "p2", "duration": 40, "user": "portrait", "videos": {"large": rend(2160, 3840, "https://cdn/2L"), "medium": rend(1080, 1920, "https://cdn/2M")}},
            {"id": 3, "pageURL": "p3", "duration": 30, "user": "good", "videos": {"large": rend(3840, 2160, "https://cdn/3L"), "medium": rend(1920, 1080, "https://cdn/3M")}},
        ]
    if q == "cargo ship":
        return [{"id": 3, "pageURL": "p3", "duration": 30, "user": "dup", "videos": {"large": rend(3840, 2160, "https://cdn/3L"), "medium": rend(1920, 1080, "https://cdn/3M")}},
                {"id": 4, "pageURL": "p4", "duration": 30, "user": "second", "videos": {"large": {"url": "", "width": 0, "height": 0, "size": 0}, "medium": rend(1920, 1080, "https://cdn/4M")}}]
    return []


def handler(req: httpx.Request) -> httpx.Response:
    if req.url.host == "pixabay.com":
        calls["api"] += 1
        p = dict(req.url.params)
        assert p["video_type"] == "film" and p["safesearch"] == "true" and p["min_width"] == "1920" and p["per_page"] == "20", p
        calls["queries"].append(p["q"])
        return httpx.Response(200, json={"total": 3, "totalHits": 3, "hits": hits_for(p["q"])})
    calls["cdn"] += 1
    calls.setdefault("urls", []).append(str(req.url))
    return httpx.Response(200, content=CLIP_BYTES)


def make_episode():
    ep = json.loads((ROOT / "episodes/sample-pilot/episode.json").read_text())
    ep["slug"] = SLUG
    b = ep["scenes"][-1]
    # three broll scenes: s05 primary hit, s06 duplicate -> fallback query, s07 nothing -> metric fallback
    for i, (q, fq) in enumerate([("container ship port", "cargo ship"), ("container ship port", "cargo ship"), ("abandoned lighthouse", "lighthouse")]):
        s = json.loads(json.dumps(b)); s["id"] = f"scene_0{5+i}"; s["visual"]["search_query"] = q; s["visual"]["fallback_query"] = fq
        ep["scenes"].append(s) if i else ep["scenes"].__setitem__(-1, s)
    return Episode.model_validate(ep)


def main():
    cache = tmp / "cache"
    client = httpx.Client(transport=httpx.MockTransport(handler))
    for d in (sf.PUBLIC_DIR / "episodes" / SLUG, sf.EPISODES_DIR / SLUG):
        shutil.rmtree(d, ignore_errors=True)

    ep = make_episode()
    f = sf.StockFetcher(SLUG, "test-key", None, client=client, cache_dir=cache)
    stats = f.process_episode(ep)
    print("run 1:", stats, "| api calls:", calls["api"], "| downloads:", calls["cdn"], calls.get("urls"))
    v = {s.id: s.visual for s in ep.scenes}
    assert v["scene_05"].video_file == f"episodes/{SLUG}/broll/scene_05.mp4"
    assert v["scene_06"].video_file == f"episodes/{SLUG}/broll/scene_06.mp4"
    assert v["scene_07"].template == "metric_callout", v["scene_07"]
    assert calls["urls"] == ["https://cdn/3M", "https://cdn/4M"], "should pick 1920 rendition, skip short/portrait/duplicate"
    man = json.loads((sf.EPISODES_DIR / SLUG / "broll_manifest.json").read_text())
    print("manifest:", [(c["scene_id"], c["video_id"], c["resolution"], c["videographer"]) for c in man["clips"]])
    assert [c["video_id"] for c in man["clips"]] == ["pixabay:3", "pixabay:4"]

    # run 2: same episode again -> keeps clips, no new API calls or downloads (and cache would serve repeats)
    api0, cdn0 = calls["api"], calls["cdn"]
    f2 = sf.StockFetcher(SLUG, "test-key", None, client=client, cache_dir=cache)
    stats2 = f2.process_episode(ep)
    print("run 2:", stats2, "| new api calls:", calls["api"] - api0, "| new downloads:", calls["cdn"] - cdn0)
    assert stats2["kept"] == 2 and calls["cdn"] == cdn0

    # run 3: fresh episode, clips deleted -> searches served from 24h cache (no API calls)
    shutil.rmtree(sf.PUBLIC_DIR / "episodes" / SLUG); (sf.EPISODES_DIR / SLUG / "broll_manifest.json").unlink()
    api0 = calls["api"]
    f3 = sf.StockFetcher(SLUG, "test-key", None, client=client, cache_dir=cache)
    f3.process_episode(make_episode())
    print("run 3 (cache): new api calls:", calls["api"] - api0)
    assert calls["api"] == api0

    # run 4: no keys -> everything falls back
    ep4 = make_episode()
    sf.StockFetcher(SLUG, None, None, client=client, cache_dir=cache).process_episode(ep4)
    assert all(s.visual.template != "broll_overlay" or s.visual.video_file for s in ep4.scenes)
    for d in (sf.PUBLIC_DIR / "episodes" / SLUG, sf.EPISODES_DIR / SLUG):
        shutil.rmtree(d, ignore_errors=True)
    print("ALL B-ROLL CHECKS PASSED")


if __name__ == "__main__":
    main()
