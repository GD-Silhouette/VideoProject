# Data-Explainer Video Engine

Local-first pipeline that turns a topic brief (plus optional research notes) into two broadcast-ready MP4s:

| Output | Composition | Format |
|---|---|---|
| `episodes/<slug>/main_16x9.mp4` | `MainEpisode` | 1920×1080, 30 fps, 8–12 min |
| `episodes/<slug>/short_9x16.mp4` | `VerticalShort` | 1080×1920, 30 fps, 40–60 s, burned-in captions |

```
topic + notes ─► Claude (claude-sonnet-5-5, structured output) ─► script + visual JSON
             ─► ElevenLabs eleven_v4 (or your own recordings)  ─► one MP3 per scene
             ─► ffprobe → duration_in_frames = ceil((sec + 0.35) × 30)
             ─► stock B-roll (Pixabay → Pexels) for broll_overlay scenes, QC'd + downloaded
             ─► episode.json ─► npx remotion render (MainEpisode, VerticalShort)
```

## Requirements

- **Python 3.10+**
- **Node.js 18+** (with `npx`)
- **FFmpeg + ffprobe** on `PATH` (`brew install ffmpeg`, `winget install Gyan.FFmpeg`, or `apt install ffmpeg`)
- Anthropic access: either sign in once with the `ant` CLI (`ant auth login`, no key needed) or an **Anthropic API key**
- An **ElevenLabs API key + voice ID** (or your own recordings via `--narration-dir`)

- Optional: a **Pixabay API key** (`PIXABAY_API_KEY`) for stock B-roll, and a Pexels key (`PEXELS_API_KEY`) as a second source. Without either, B-roll scenes render as their fallback metric card.

None of these are needed for the sample render.

## Setup

```bash
# 1. Python
python3 -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r pipeline/requirements.txt

# 2. Remotion
cd remotion && npm install && cd ..

# 3. Keys
cp .env.example .env                 # then fill in the values (Windows: copy .env.example .env)
```

Remotion downloads its own headless Chrome on the first render. If your machine blocks that download, point it at an installed Chrome instead:
`export REMOTION_BROWSER_EXECUTABLE="/path/to/chrome"`.

## Render the sample pilot (no API credits)

`episodes/sample-pilot/episode.json` is a 4-scene episode with no audio, for testing the renderer.

```bash
cd remotion
npx remotion render MainEpisode   ../episodes/sample-pilot/main_16x9.mp4  --props=../episodes/sample-pilot/episode.json
npx remotion render VerticalShort ../episodes/sample-pilot/short_9x16.mp4 --props=../episodes/sample-pilot/episode.json
npx remotion studio                  # live preview in the browser
```

## Run the pipeline

### Recommended: two steps (review the script before spending narration credits)

```powershell
# Step 1 — Claude writes the script only (no ElevenLabs, no Pixabay, no render)
python pipeline/build_episode.py --topic "Why the AI Boom Is Straining the Power Grid" --data-file notes/ai-grid.txt --dry-run
#   → episodes/why-the-ai-boom-is-straining-the-power-grid/episode.json
#   → episodes/why-the-ai-boom-is-straining-the-power-grid/claims_to_verify.md

# Review: fact-check claims_to_verify.md, edit episode.json by hand (narration, titles, numbers, B-roll queries),
# and preview in the browser with:  cd remotion; npx remotion studio

# Step 2 — narrate, time, fetch B-roll and render from YOUR edited file (no Claude call)
python pipeline/build_episode.py --episode-json episodes/why-the-ai-boom-is-straining-the-power-grid/episode.json --render
```

Step 2 never calls Claude and never rewrites your script: it only fills in `audio_file`, `duration_in_frames`, B-roll `video_file` and the Short range. It keeps the JSON's own `slug` and `theme` (pass `--theme` to override). `--topic "<same topic>" --skip-llm` does the same using `episodes/<slug>/episode.json`.

**Narration is reused when nothing changed.** Each scene's MP3 is fingerprinted (text + voice + model) in `remotion/public/episodes/<slug>/tts_manifest.json`. Re-running step 2 after editing one scene re-voices only that scene, which matters on the ElevenLabs free tier. `--force-tts` re-voices everything.

Re-render only (no ElevenLabs, no Pixabay): `--episode-json <file> --skip-tts --skip-broll --render`.

### Other examples

```bash
# Everything in one go: script → narration → timing → B-roll → both MP4s
python pipeline/build_episode.py --topic "Why Global Shipping Choke Points Are Driving Inflation" --data-file notes/shipping.txt --render

# Use your own recorded narration instead of ElevenLabs (scene_01.mp3, scene_02.mp3 … or .wav/.m4a)
python pipeline/build_episode.py --episode-json episodes/<slug>/episode.json --narration-dir ~/recordings/ep01 --render
```

| Flag | What it does |
|---|---|
| `--topic` | Topic brief: Claude writes a new script. Also sets the slug unless `--slug` is given. (One of `--topic` / `--episode-json` is required.) |
| `--episode-json` | Build from an existing `episode.json`: no Claude call, your edits kept. |
| `--skip-llm` | With `--topic`: load `episodes/<slug>/episode.json` instead of calling Claude. |
| `--force-tts` | Re-voice every scene even if its narration is unchanged. |
| `--data-file` | Notes/statistics Claude must ground the script in. |
| `--theme light\|dark` | Visual theme (default `light` for new scripts; the JSON's own theme with `--episode-json`). |
| `--dry-run` | Claude only; estimated `duration_in_frames`; no TTS, no render. |
| `--render` | Full pipeline including both renders. Without it, the default run stops after `episode.json` + audio. |
| `--skip-tts` | No ElevenLabs calls. Finds each scene's existing audio (the path in episode.json, else `remotion/public/episodes/<slug>/narration/<scene_id>.mp3`, else `remotion/public/episodes/<slug>/<scene_id>.mp3`, else `--narration-dir`) and re-times it with ffprobe. |
| `--skip-broll` | No stock-API calls; keep the B-roll clips already in `remotion/public/episodes/<slug>/broll/`. |
| `--narration-dir` | Use your recordings named `<scene_id>.mp3`/`.wav` instead of TTS. |
| `--slug`, `--model`, `--tts-model` | Overrides (`ANTHROPIC_MODEL`, `ELEVENLABS_MODEL_ID` env vars also work). |

Each Claude run also writes `episodes/<slug>/claims_to_verify.md`: every number and claim in the script, with the source Claude relied on, plus the full narration. **Fact-check it before publishing.**

Recommended loop: `--topic ... --dry-run` → read `claims_to_verify.md` and edit `episodes/<slug>/episode.json` → preview in `npx remotion studio` → `--episode-json episodes/<slug>/episode.json --render`. Re-running that last command only re-voices scenes whose narration changed.

## Stock B-roll

About 20–30% of scenes (the hook and section openers) use the `broll_overlay` template: full-bleed stock footage with a slow push-in, a dark scrim and a lower-third headline. After ffprobe fixes each scene's length, `pipeline/stock_fetcher.py`:

1. Searches Pixabay videos (`video_type=film`, `safesearch=true`, `min_width=1920`, `per_page=20`) with the scene's `search_query`, then its `fallback_query`. If nothing qualifies and `PEXELS_API_KEY` is set, it tries Pexels with the same filters.
2. Keeps only clips that are **at least as long as the scene + 0.5 s** (no looping), **strictly landscape, ≥ 1920 px wide** (preferring a ~1920 rendition over 4K), and **not already used** in the episode. It re-checks the downloaded file with ffprobe.
3. Downloads the winner to `remotion/public/episodes/<slug>/broll/<scene_id>.mp4` (never hotlinked), and logs provider, id, page URL, videographer, resolution and duration in `episodes/<slug>/broll_manifest.json`.
4. Caches every search response for 24 h in `episodes/.cache/` (Pixabay's API terms), so test runs don't hit the 100 requests/minute limit.
5. If no clip passes, the scene becomes a `metric_callout` built from its `fallback_metric`. Remotion also renders that fallback whenever `video_file` is null, so a render never shows a blank frame.

Swap a clip by hand: drop your MP4 over `remotion/public/episodes/<slug>/broll/<scene_id>.mp4`, then run `--skip-tts --skip-broll`. Re-runs without `--skip-broll` keep any existing clip that still covers the scene, including one left by an interrupted run. Downloads go to a `<scene_id>_<pid>.part` file that is moved into place with retries, so a Windows Defender scan (WinError 32) doesn't abort the run; leftover `.part` files are swept at startup.

Try a search without downloading anything: `python pipeline/stock_fetcher.py "container ship port" --seconds 20`.

Pixabay asks that you show where footage comes from. `broll_manifest.json` has the credits for your video description.

## Offline self-test

Runs the whole Python pipeline with Claude and ElevenLabs intercepted at the HTTP layer (real SDK requests, canned responses, synthetic tone audio), then optionally renders:

```bash
python tests/offline_selftest.py            # script → TTS → ffprobe → episode.json
python tests/offline_selftest.py --render   # …and both MP4s
python tests/broll_selftest.py              # B-roll search/QC/cache/download/fallback with a mocked Pixabay
python tests/schema_smoketest.py            # flat LLM schema is union-free and round-trips every template
python tests/episode_json_selftest.py       # --episode-json / --skip-llm, edits kept, unchanged narration reused
python tests/resume_selftest.py             # --skip-tts audio re-discovery, Windows file-lock retry, clip reuse
```

## Layout

```
.env.example  .gitignore  README.md
pipeline/   requirements.txt  schemas.py  prompts.py  build_episode.py  stock_fetcher.py
remotion/   src/types/episode.ts  src/theme.ts  src/Root.tsx
            src/components/{TitleCard,LineChartScene,BarComparisonScene,MetricCalloutScene,BrollOverlayScene,CaptionOverlay,SceneFrame,SceneRenderer}.tsx
            src/compositions/{MainEpisode,VerticalShort}.tsx  src/lib/{format,layout}.ts
            public/episodes/<slug>/   ← narration MP3s + a copy of episode.json (staticFile root)
episodes/   sample-pilot/episode.json  <slug>/{episode.json,claims_to_verify.md,broll_manifest.json,main_16x9.mp4,short_9x16.mp4}
tests/      offline_selftest.py  broll_selftest.py  schema_smoketest.py  episode_json_selftest.py  resume_selftest.py
```

`remotion/src/types/episode.ts` and `pipeline/schemas.py` define the same schema; change both together.

## Notes on API choices

- **Claude:** `client.beta.messages.stream(..., output_format=LLMEpisodeDraft)` sends a flat, union-free schema as `output_config.format` (the full 5-way `Episode` union compiled into too large a grammar and the API returned a 400). Every scene fills the same flat fields; `schemas.draft_to_episode()` converts the result deterministically into the render-ready `Episode`. `tests/schema_smoketest.py` checks the schema stays union-free and that every template round-trips. Adaptive thinking at `effort: "high"`. Server-side refusal fallback (`fallbacks: "default"`) is on.
- **ElevenLabs:** `eleven_v4` is served through the **Text to Dialogue** API (`client.text_to_dialogue.convert`), not `text_to_speech.convert`. Its continuity fields are `previous_text` / `future_text` (max 100 characters each), which the pipeline fills from the neighbouring scenes. Set `--tts-model eleven_multilingual_v2` (or another TTS model) to use `text_to_speech.convert` with full `previous_text` / `next_text` instead.
- **Design system:** `remotion/src/theme.ts` holds the light/dark tokens, safe zones (80 px on 16:9; 64 px sides and 180 px top/bottom on 9:16, plus a caption band) and `SETTLE_FRAMES = 40`. Primary chart animation settles by frame 40. A slow scale drift and point/bar pulses keep every scene moving.
