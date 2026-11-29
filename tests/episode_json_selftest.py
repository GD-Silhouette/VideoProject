"""Offline test of --episode-json / --skip-llm and narration reuse (mocked Claude + ElevenLabs).

Usage:  .venv/bin/python tests/episode_json_selftest.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "tests"))

import anthropic  # noqa: E402
import httpx  # noqa: E402
import httpx2  # noqa: E402
import build_episode as be  # noqa: E402
import offline_selftest as ot  # noqa: E402

SLUG = "episode-json-selftest"
EP_JSON = ROOT / "episodes" / SLUG / "episode.json"


def patch_clients():
    real_a = anthropic.Anthropic
    anthropic.Anthropic = lambda **kw: real_a(api_key="test", http_client=httpx2.Client(transport=httpx2.MockTransport(ot.claude_handler)), **kw)  # type: ignore
    from elevenlabs import client as el
    real_e = el.ElevenLabs
    el.ElevenLabs = lambda **kw: real_e(httpx_client=httpx.Client(transport=httpx.MockTransport(ot.eleven_handler)), **kw)  # type: ignore
    os.environ.update(ANTHROPIC_API_KEY="test", ELEVENLABS_API_KEY="test", ELEVENLABS_VOICE_ID="voice_test")
    os.environ.pop("PIXABAY_API_KEY", None); os.environ.pop("PEXELS_API_KEY", None)


def counts():
    return ("claude_body" in ot.captured, len(ot.captured.get("eleven", [])))


def reset():
    ot.captured.clear()


def cleanup():
    for d in (ROOT / "episodes" / SLUG, ROOT / "remotion/public/episodes" / SLUG):
        shutil.rmtree(d, ignore_errors=True)


def expect_exit(argv, needle):
    try:
        be.parse_args(argv)
    except SystemExit as e:
        assert e.code == 2
        print(f"  rejected as expected: {' '.join(argv) or '(no args)'}")
        return
    raise AssertionError(f"should have been rejected: {argv} ({needle})")


def main():
    cleanup(); patch_clients()
    print("argparse:")
    expect_exit([], "one of --topic/--episode-json required")
    expect_exit(["--topic", "x", "--episode-json", "episodes/sample-pilot/episode.json"], "mutually exclusive")
    expect_exit(["--episode-json", "episodes/sample-pilot/episode.json", "--dry-run"], "dry-run + json")

    # 1. dry run creates the script (one Claude call, no TTS)
    reset(); assert be.main(["--topic", "Self test", "--slug", SLUG, "--dry-run"]) == 0
    assert counts() == (True, 0), counts()
    print("1. --topic --dry-run: 1 Claude call, 0 TTS")

    # 2. hand-edit narration + a headline, then build from the JSON: no Claude, all scenes voiced, edits kept
    data = json.loads(EP_JSON.read_text(encoding="utf-8"))
    data["scenes"][1]["narration_text"] = "Hand edited narration for scene two. " * 6
    data["scenes"][2]["visual"]["title"] = "My edited chart title"
    data["theme"] = "dark"
    EP_JSON.write_text(json.dumps(data, indent=2), encoding="utf-8")
    reset(); assert be.main(["--episode-json", str(EP_JSON)]) == 0
    claude, tts = counts()
    assert not claude and tts == len(data["scenes"]), counts()
    out = json.loads(EP_JSON.read_text(encoding="utf-8"))
    assert out["scenes"][1]["narration_text"] == data["scenes"][1]["narration_text"]
    assert out["scenes"][2]["visual"]["title"] == "My edited chart title"
    assert out["theme"] == "dark" and all(s["audio_file"] for s in out["scenes"])
    print(f"2. --episode-json: 0 Claude calls, {tts} TTS clips, edits + theme kept, durations from ffprobe")

    # 3. edit one scene again -> only that scene is re-voiced
    out["scenes"][3]["narration_text"] += " One more sentence."
    EP_JSON.write_text(json.dumps(out, indent=2), encoding="utf-8")
    reset(); assert be.main(["--episode-json", str(EP_JSON), "--theme", "light"]) == 0
    assert counts() == (False, 1), counts()
    assert json.loads(EP_JSON.read_text())["theme"] == "light"
    print("3. re-run after editing one scene: only 1 clip re-synthesized; --theme override applied")

    # 4. --topic --skip-llm loads the same file, no Claude, no TTS (nothing changed)
    reset(); assert be.main(["--topic", "Self test", "--slug", SLUG, "--skip-llm"]) == 0
    assert counts() == (False, 0), counts()
    print("4. --topic --skip-llm: 0 Claude calls, 0 TTS (all clips reused)")

    # 5. --skip-llm on a slug with no episode.json -> clear error, no Claude call
    reset(); assert be.main(["--topic", "Nothing here yet", "--skip-llm"]) == 1
    assert counts() == (False, 0)
    print("5. --skip-llm without an episode.json: clean error, no API calls")

    cleanup()
    print("ALL EPISODE-JSON CHECKS PASSED")


if __name__ == "__main__":
    main()
