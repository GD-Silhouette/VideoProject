"""Offline end-to-end self-test: no API credits spent.

* Claude: the real SDK builds the real request; we intercept it at the HTTP
  layer, check the body (model, structured-output schema, fallbacks) and reply
  with a canned streamed response built from episodes/sample-pilot.
* ElevenLabs: the real SDK call is intercepted; we check the request and reply
  with a locally generated MP3 (ffmpeg sine tone, length ~ word count).
* Then ffprobe timing, episode.json writing and (with --render) Remotion run for real.

Usage:  .venv/bin/python tests/offline_selftest.py [--render]
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
sys.path.insert(0, str(ROOT / "tests"))

import anthropic  # noqa: E402
import httpx  # noqa: E402  (elevenlabs transport)
import build_episode as be  # noqa: E402

SLUG = "pipeline-selftest"
sample = json.loads((ROOT / "episodes/sample-pilot/episode.json").read_text())
from schema_smoketest import flatten  # noqa: E402

draft = {
    "episode_title": sample["episode_title"],
    "slug": "ignored-by-pipeline",
    "theme": "light",
    "shorts_start_index": 1,
    "shorts_end_index": 3,
    "scenes": [flatten(s) for s in sample["scenes"]],
    "claims_to_verify": ["Drewry WCI peaked near $5,900/FEU in July 2024 (Drewry)."],
}
captured: dict = {}


def sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def claude_handler(request):
    body = json.loads(request.content)
    captured["claude_body"] = body
    captured["claude_headers"] = dict(request.headers)
    text = json.dumps(draft)
    stream = "".join([
        sse("message_start", {"type": "message_start", "message": {
            "id": "msg_test", "type": "message", "role": "assistant", "model": body["model"],
            "content": [], "stop_reason": None, "stop_sequence": None,
            "usage": {"input_tokens": 1000, "output_tokens": 1}}}),
        sse("content_block_start", {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}}),
        sse("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}}),
        sse("content_block_stop", {"type": "content_block_stop", "index": 0}),
        sse("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None},
                              "usage": {"output_tokens": 2000}}),
        sse("message_stop", {"type": "message_stop"}),
    ])
    import httpx2
    return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=stream.encode())


def fake_mp3(words: int) -> bytes:
    secs = max(1.0, words / 2.6)
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "a.mp3"
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency=220:duration={secs:.2f}",
                        "-ac", "1", "-ar", "44100", "-b:a", "128k", str(out)], check=True)
        return out.read_bytes()


def eleven_handler(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    captured.setdefault("eleven", []).append({"url": str(request.url), "body": body})
    text = body["inputs"][0]["text"] if "inputs" in body else body["text"]
    return httpx.Response(200, headers={"content-type": "audio/mpeg"}, content=fake_mp3(len(text.split())))


def main() -> int:
    import httpx2
    real_anthropic = anthropic.Anthropic
    anthropic.Anthropic = lambda **kw: real_anthropic(api_key="test", http_client=httpx2.Client(transport=httpx2.MockTransport(claude_handler)), **kw)  # type: ignore

    from elevenlabs import client as el_client
    real_el = el_client.ElevenLabs
    el_client.ElevenLabs = lambda **kw: real_el(httpx_client=httpx.Client(transport=httpx.MockTransport(eleven_handler)), **kw)  # type: ignore

    os.environ.update(ANTHROPIC_API_KEY="test", ELEVENLABS_API_KEY="test", ELEVENLABS_VOICE_ID="voice_test")
    args = ["--topic", "Pipeline self test", "--slug", SLUG, "--theme", "dark", "--force-tts"]
    if "--render" in sys.argv:
        args.append("--render")
    rc = be.main(args)
    assert rc == 0, rc

    b = captured["claude_body"]
    fmt = b["output_config"]["format"]
    print("\n== Claude request ==")
    print("model:", b["model"], "| max_tokens:", b["max_tokens"], "| thinking:", b.get("thinking"), "| effort:", b["output_config"].get("effort"))
    print("output_config.format.type:", fmt["type"], "| schema top-level keys:", sorted(fmt["schema"]["properties"]))
    assert "anyOf" not in json.dumps(fmt["schema"]), "schema sent to Claude must be union-free"
    print("fallbacks:", b.get("fallbacks"), "| anthropic-beta:", captured["claude_headers"].get("anthropic-beta"), "| stream:", b.get("stream"))
    print("\n== ElevenLabs requests ==")
    for r in captured["eleven"]:
        bb = r["body"]
        print(r["url"].split("?")[0], "| model:", bb.get("model_id"), "| prev:", repr((bb.get("previous_text") or "")[:30]),
              "| future:", repr((bb.get("future_text") or "")[:30]), "| fmt:", r["url"].split("output_format=")[-1])
    ep = json.loads((ROOT / "episodes" / SLUG / "episode.json").read_text())
    print("\n== episode.json ==")
    for s in ep["scenes"]:
        print(s["id"], s["audio_file"], s["duration_in_frames"])
    print("shorts_scene_range:", ep["shorts_scene_range"], "theme:", ep["theme"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
