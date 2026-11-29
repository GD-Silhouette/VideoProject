"""Stock B-roll sourcing, quality control and local hosting.

Runs after ffprobe has locked each scene's duration. For every `broll_overlay`
scene it searches Pixabay (then, optionally, Pexels), keeps only live-action,
landscape, >=1920px clips that are long enough to cover the scene without
looping, downloads the winner into remotion/public/episodes/<slug>/broll/ and
records it in episodes/<slug>/broll_manifest.json for licensing records.

If nothing passes QC, the scene is converted to a `metric_callout` built from
its `fallback_metric`, so a render never fails or shows a blank frame.

Standalone check (one free search, no download):
    python pipeline/stock_fetcher.py "container ship port" --seconds 20
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Set

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from schemas import FPS, BrollOverlayVisual, Episode, MetricCalloutVisual, Scene  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PUBLIC_DIR = ROOT / "remotion" / "public"
EPISODES_DIR = ROOT / "episodes"
CACHE_DIR = EPISODES_DIR / ".cache"

PIXABAY_URL = "https://pixabay.com/api/videos/"
# Pexels' current docs list /v1/videos/search and say the unversioned /videos/ path will be deprecated.
PEXELS_URL = "https://api.pexels.com/v1/videos/search"
CACHE_TTL_SECONDS = 24 * 60 * 60
MIN_WIDTH = 1920
PREFERRED_MAX_WIDTH = 2560
DURATION_PAD_SECONDS = 0.5
MAX_DOWNLOAD_BYTES = 600 * 1024 * 1024
MAX_DOWNLOAD_ATTEMPTS = 3
USER_AGENT = "data-explainer-engine/1.0 (+stock b-roll fetcher)"

Log = Callable[[str], None]


@dataclass
class Candidate:
    provider: str  # "pixabay" | "pexels"
    video_id: str  # e.g. "pixabay:12345"
    url: str
    width: int
    height: int
    duration: float
    page_url: str
    videographer: str
    size: int = 0
    query: str = ""


# ── helpers ────────────────────────────────────────────────────────────────


def required_clip_seconds(scene: Scene) -> int:
    """A clip must outlast the scene (incl. breath buffer) so it never ends early."""
    return math.ceil(scene.duration_in_frames / FPS + DURATION_PAD_SECONDS)


def pick_rendition(renditions: List[dict]) -> Optional[dict]:
    """Strictly landscape, >= 1920 wide; prefer the one closest to 1920 (<= 2560)."""
    ok = [
        r for r in renditions
        if r.get("url") and int(r.get("width") or 0) >= MIN_WIDTH
        and int(r.get("width") or 0) > int(r.get("height") or 0)
    ]
    if not ok:
        return None
    preferred = [r for r in ok if int(r["width"]) <= PREFERRED_MAX_WIDTH]
    pool = preferred or ok
    return min(pool, key=lambda r: abs(int(r["width"]) - MIN_WIDTH))


def replace_with_retry(src: Path, dst: Path, attempts: int = 5, delay: float = 0.25) -> None:
    """os.replace that survives a brief Windows lock (WinError 32: Defender / indexer scanning the new file)."""
    for i in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if i == attempts - 1:
                raise
            time.sleep(delay)


def unlink_quietly(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass  # still locked on Windows; the startup sweep removes it next run


def probe_video(path: Path) -> Optional[dict]:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height:format=duration", "-of", "json", str(path)],
            check=True, capture_output=True, text=True,
        ).stdout
        data = json.loads(out)
        st = (data.get("streams") or [{}])[0]
        return {
            "width": int(st.get("width") or 0),
            "height": int(st.get("height") or 0),
            "duration": float(data.get("format", {}).get("duration") or 0),
        }
    except (subprocess.CalledProcessError, ValueError, FileNotFoundError):
        return None


def to_fallback(visual: BrollOverlayVisual) -> MetricCalloutVisual:
    fm = visual.fallback_metric
    return MetricCalloutVisual(
        template="metric_callout",
        title=fm.title,
        metric_value=fm.metric_value,
        prefix=fm.prefix,
        suffix=fm.suffix,
        decimals=max(0, min(4, fm.decimals)),
        context_line=fm.context_line,
        source=visual.source_label.removeprefix("Source:").strip(),
    )


# ── fetcher ────────────────────────────────────────────────────────────────


class StockFetcher:
    def __init__(
        self,
        slug: str,
        pixabay_key: Optional[str],
        pexels_key: Optional[str] = None,
        log: Log = print,
        client: Optional[httpx.Client] = None,
        cache_dir: Path = CACHE_DIR,
    ) -> None:
        self.slug = slug
        self.pixabay_key = (pixabay_key or "").strip()
        self.pexels_key = (pexels_key or "").strip()
        self.log = log
        self.client = client or httpx.Client(
            timeout=httpx.Timeout(30.0, read=120.0),
            follow_redirects=True,
            headers={"User-Agent": USER_AGENT},
        )
        self.cache_dir = cache_dir
        self.used_video_ids: Set[str] = set()
        self.broll_dir = PUBLIC_DIR / "episodes" / slug / "broll"
        self.manifest_path = EPISODES_DIR / slug / "broll_manifest.json"

    @property
    def has_any_provider(self) -> bool:
        return bool(self.pixabay_key or self.pexels_key)

    # ── cached search ──

    def _cached_get(self, provider: str, url: str, params: Dict[str, str], headers: Dict[str, str]) -> dict:
        public = {k: v for k, v in params.items() if k != "key"}
        digest = hashlib.sha256(json.dumps([url, public], sort_keys=True).encode()).hexdigest()[:24]
        path = self.cache_dir / provider / f"{digest}.json"
        if path.exists():
            try:
                cached = json.loads(path.read_text(encoding="utf-8"))
                if time.time() - cached.get("fetched_at", 0) < CACHE_TTL_SECONDS:
                    return cached["response"]
            except (ValueError, KeyError):
                pass
        for attempt in range(2):
            resp = self.client.get(url, params=params, headers=headers)
            if resp.status_code == 429 and attempt == 0:
                wait = int(resp.headers.get("X-RateLimit-Reset") or 30)
                self.log(f"    {provider} rate limit hit; waiting {wait}s")
                time.sleep(min(max(wait, 1), 90))
                continue
            resp.raise_for_status()
            break
        data = resp.json()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"fetched_at": time.time(), "query": public, "response": data}), encoding="utf-8")
        return data

    # ── providers ──

    def search_pixabay(self, query: str, min_seconds: int) -> List[Candidate]:
        if not self.pixabay_key:
            return []
        params = {
            "key": self.pixabay_key,
            "q": query[:100],
            "video_type": "film",  # live action only (no CGI/animation)
            "safesearch": "true",
            "min_width": str(MIN_WIDTH),
            "per_page": "20",
        }
        data = self._cached_get("pixabay", PIXABAY_URL, params, {})
        out = []
        for hit in data.get("hits", []):
            vid = f"pixabay:{hit.get('id')}"
            if vid in self.used_video_ids or float(hit.get("duration") or 0) < min_seconds:
                continue
            videos = hit.get("videos") or {}
            rend = pick_rendition([videos.get("large") or {}, videos.get("medium") or {}])
            if not rend:
                continue
            out.append(Candidate(
                provider="pixabay", video_id=vid, url=rend["url"],
                width=int(rend["width"]), height=int(rend["height"]),
                duration=float(hit["duration"]), page_url=hit.get("pageURL", ""),
                videographer=hit.get("user", ""), size=int(rend.get("size") or 0), query=query,
            ))
        return out

    def search_pexels(self, query: str, min_seconds: int) -> List[Candidate]:
        if not self.pexels_key:
            return []
        params = {"query": query[:100], "orientation": "landscape", "size": "large", "per_page": "20"}
        data = self._cached_get("pexels", PEXELS_URL, params, {"Authorization": self.pexels_key})
        out = []
        for v in data.get("videos", []):
            vid = f"pexels:{v.get('id')}"
            if vid in self.used_video_ids or float(v.get("duration") or 0) < min_seconds:
                continue
            files = [
                {"url": f.get("link"), "width": f.get("width"), "height": f.get("height")}
                for f in v.get("video_files", [])
                if f.get("file_type") == "video/mp4" and f.get("link")
            ]
            rend = pick_rendition(files)
            if not rend:
                continue
            out.append(Candidate(
                provider="pexels", video_id=vid, url=rend["url"],
                width=int(rend["width"]), height=int(rend["height"]),
                duration=float(v["duration"]), page_url=v.get("url", ""),
                videographer=(v.get("user") or {}).get("name", ""), query=query,
            ))
        return out

    def find_candidates(self, visual: BrollOverlayVisual, min_seconds: int) -> List[Candidate]:
        queries = [q for q in dict.fromkeys([visual.search_query.strip(), visual.fallback_query.strip()]) if q]
        for search in (self.search_pixabay, self.search_pexels):
            for q in queries:
                try:
                    found = search(q, min_seconds)
                except httpx.HTTPError as e:
                    self.log(f"    search failed ({search.__name__}, '{q}'): {e}")
                    continue
                if found:
                    return found
        return []

    # ── download ──

    def download(self, cand: Candidate, dest: Path, min_seconds: int) -> bool:
        if cand.size and cand.size > MAX_DOWNLOAD_BYTES:
            return False
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(f"{dest.stem}_{os.getpid()}.part")
        try:
            with self.client.stream("GET", cand.url) as resp:
                resp.raise_for_status()
                written = 0
                with open(tmp, "wb") as f:
                    for chunk in resp.iter_bytes(1024 * 256):
                        written += len(chunk)
                        if written > MAX_DOWNLOAD_BYTES:
                            raise ValueError("clip larger than download cap")
                        f.write(chunk)
                    f.flush()
                    os.fsync(f.fileno())
            # Both the file handle and the HTTP stream are closed here.
        except (httpx.HTTPError, ValueError, OSError) as e:
            self.log(f"    download failed for {cand.video_id}: {e}")
            unlink_quietly(tmp)
            return False
        # Post-download QC on the actual file, not just the API metadata.
        info = probe_video(tmp)
        if not info or info["width"] < MIN_WIDTH or info["width"] <= info["height"] or info["duration"] < min_seconds - 0.25:
            self.log(f"    {cand.video_id} failed file QC ({info}); trying next")
            unlink_quietly(tmp)
            return False
        cand.duration = round(info["duration"], 2)
        cand.width, cand.height = info["width"], info["height"]
        try:
            replace_with_retry(tmp, dest)
        except OSError as e:
            self.log(f"    could not move {tmp.name} into place ({e}); trying next")
            unlink_quietly(tmp)
            return False
        return True

    def sweep_partial_downloads(self) -> None:
        """Remove .part files left by an interrupted or crashed run."""
        if not self.broll_dir.is_dir():
            return
        for part in self.broll_dir.glob("*.part"):
            unlink_quietly(part)
            if not part.exists():
                self.log(f"  removed leftover partial download {part.name}")

    # ── manifest ──

    def _load_manifest(self) -> Dict[str, dict]:
        if self.manifest_path.exists():
            try:
                return {e["scene_id"]: e for e in json.loads(self.manifest_path.read_text(encoding="utf-8"))["clips"]}
            except (ValueError, KeyError, TypeError):
                pass
        return {}

    def _save_manifest(self, entries: Dict[str, dict]) -> None:
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "slug": self.slug,
            "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "note": "Licensing record for stock footage used in this episode.",
            "clips": sorted(entries.values(), key=lambda e: e["scene_id"]),
        }
        self.manifest_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    # ── main entry ──

    def process_episode(self, ep: Episode) -> Dict[str, int]:
        """Fill video_file for every broll_overlay scene, or convert it to metric_callout."""
        stats = {"fetched": 0, "kept": 0, "fallback": 0}
        manifest = self._load_manifest()
        broll_scenes = [s for s in ep.scenes if s.visual.template == "broll_overlay"]
        if not broll_scenes:
            return stats
        self.sweep_partial_downloads()
        # Clips we keep stay reserved so they are not picked twice.
        for s in broll_scenes:
            entry = manifest.get(s.id)
            if entry and entry.get("video_id"):
                self.used_video_ids.add(entry["video_id"])

        for scene in broll_scenes:
            visual: BrollOverlayVisual = scene.visual  # type: ignore[assignment]
            need = required_clip_seconds(scene)
            dest = self.broll_dir / f"{scene.id}.mp4"
            rel = f"episodes/{self.slug}/broll/{scene.id}.mp4"

            # Reuse an existing clip (fetched earlier or swapped in by hand) if it still covers the scene.
            # Check the path in episode.json first, then broll/<scene_id>.mp4 (e.g. after an interrupted run).
            candidates_on_disk = [PUBLIC_DIR / visual.video_file] if visual.video_file else []
            if dest not in candidates_on_disk:
                candidates_on_disk.append(dest)
            reused = False
            for existing in candidates_on_disk:
                if not existing.exists():
                    continue
                info = probe_video(existing)
                if info and info["duration"] >= need - 0.25 and info["width"] > info["height"]:
                    visual.video_file = existing.relative_to(PUBLIC_DIR).as_posix()
                    stats["kept"] += 1
                    self.log(f"  {scene.id}: keeping {visual.video_file} ({info['duration']:.1f}s)")
                    reused = True
                    break
                self.log(f"  {scene.id}: {existing.name} is unreadable, too short or not landscape; re-sourcing")
            if reused:
                continue

            chosen: Optional[Candidate] = None
            if self.has_any_provider:
                self.log(f"  {scene.id}: searching '{visual.search_query}' (needs >= {need}s)")
                for cand in self.find_candidates(visual, need)[:MAX_DOWNLOAD_ATTEMPTS]:
                    if self.download(cand, dest, need):
                        chosen = cand
                        break
                    self.used_video_ids.add(cand.video_id)

            if chosen:
                self.used_video_ids.add(chosen.video_id)
                visual.video_file = rel
                manifest[scene.id] = {
                    "scene_id": scene.id,
                    "provider": chosen.provider,
                    "video_id": chosen.video_id,
                    "page_url": chosen.page_url,
                    "videographer": chosen.videographer,
                    "resolution": f"{chosen.width}x{chosen.height}",
                    "duration": chosen.duration,
                    "query": chosen.query,
                    "file": rel,
                }
                stats["fetched"] += 1
                self.log(f"  {scene.id}: {chosen.video_id} {chosen.width}x{chosen.height} {chosen.duration:.0f}s by {chosen.videographer}")
            else:
                reason = "no stock API key set" if not self.has_any_provider else "no clip passed QC"
                self.log(f"  warning: {scene.id}: {reason} for '{visual.search_query}' / "
                         f"'{visual.fallback_query}'; using fallback metric_callout")
                scene.visual = to_fallback(visual)
                manifest.pop(scene.id, None)
                stats["fallback"] += 1

        self._save_manifest(manifest)
        return stats


# ── standalone check ───────────────────────────────────────────────────────


def _main() -> int:
    import argparse

    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    p = argparse.ArgumentParser(description="Run one stock search and show the clips that pass QC (no download).")
    p.add_argument("query")
    p.add_argument("--seconds", type=float, default=20.0, help="Scene length the clip must cover.")
    args = p.parse_args()
    f = StockFetcher("adhoc", os.environ.get("PIXABAY_API_KEY"), os.environ.get("PEXELS_API_KEY"))
    if not f.has_any_provider:
        print("Set PIXABAY_API_KEY (or PEXELS_API_KEY) in .env first.")
        return 1
    need = math.ceil(args.seconds + DURATION_PAD_SECONDS)
    cands = f.search_pixabay(args.query, need) or f.search_pexels(args.query, need)
    print(f"{len(cands)} clip(s) pass QC for '{args.query}' (>= {need}s, landscape, >= {MIN_WIDTH}px):")
    for c in cands[:10]:
        print(f"  {c.video_id:18} {c.width}x{c.height} {c.duration:>4.0f}s {c.size / 1e6:6.1f} MB  {c.page_url}")
    return 0


if __name__ == "__main__":
    sys.exit(_main())
