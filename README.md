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
             ─► episode.json ─► npx remotion render (MainEpisode, VerticalShort)
```

## Requirements

- **Python 3.10+**
- **Node.js 18+** (with `npx`)
- **FFmpeg + ffprobe** on `PATH` (`brew install ffmpeg`, `winget install Gyan.FFmpeg`, or `apt install ffmpeg`)
- Anthropic access: either sign in once with the `ant` CLI (`ant auth login`, no key needed) or an **Anthropic API key**
- An **ElevenLabs API key + voice ID** (or your own recordings via `--narration-dir`)

Neither is needed for the sample render.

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

```bash
# Dry run: Claude writes episode.json with estimated timings (no TTS, no render)
python pipeline/build_episode.py --topic "Why Global Shipping Choke Points Are Driving Inflation" --dry-run

# Full run: script → narration → timing → both MP4s
python pipeline/build_episode.py \
  --topic "Why Global Shipping Choke Points Are Driving Inflation" \
  --data-file notes/shipping.txt --theme light --render

# Re-render after editing episode.json or swapping audio (no Claude/ElevenLabs spend)
python pipeline/build_episode.py --topic "Why Global Shipping Choke Points Are Driving Inflation" --skip-tts

# Use your own recorded narration instead of ElevenLabs
#   put scene_01.mp3, scene_02.mp3 … (or .wav/.m4a) in one folder
python pipeline/build_episode.py --topic "..." --narration-dir ~/recordings/ep01 --render
```

| Flag | What it does |
|---|---|
| `--topic` (required) | Topic brief. Also sets the slug unless `--slug` is given. |
| `--data-file` | Notes/statistics Claude must ground the script in. |
| `--theme light\|dark` | Visual theme (default `light`). |
| `--dry-run` | Claude only; estimated `duration_in_frames`; no TTS, no render. |
| `--render` | Full pipeline including both renders. Without it, the default run stops after `episode.json` + audio. |
| `--skip-tts` | Reuse `episodes/<slug>/episode.json` and existing audio, re-measure with ffprobe, re-render. |
| `--narration-dir` | Use your recordings named `<scene_id>.mp3`/`.wav` instead of TTS. |
| `--slug`, `--model`, `--tts-model` | Overrides (`ANTHROPIC_MODEL`, `ELEVENLABS_MODEL_ID` env vars also work). |

Each Claude run also writes `episodes/<slug>/claims_to_verify.md`: every number and claim in the script, with the source Claude relied on, plus the full narration. **Fact-check it before publishing.**

Recommended loop: `--dry-run` → read `claims_to_verify.md` and edit `episodes/<slug>/episode.json` → preview in `npx remotion studio` → full run with `--narration-dir`, or a TTS run followed by `--skip-tts`.

## Offline self-test

Runs the whole Python pipeline with Claude and ElevenLabs intercepted at the HTTP layer (real SDK requests, canned responses, synthetic tone audio), then optionally renders:

```bash
python tests/offline_selftest.py            # script → TTS → ffprobe → episode.json
python tests/offline_selftest.py --render   # …and both MP4s
```

## Layout

```
.env.example  .gitignore  README.md
pipeline/   requirements.txt  schemas.py  prompts.py  build_episode.py
remotion/   src/types/episode.ts  src/theme.ts  src/Root.tsx
            src/components/{TitleCard,LineChartScene,BarComparisonScene,MetricCalloutScene,CaptionOverlay,SceneFrame,SceneRenderer}.tsx
            src/compositions/{MainEpisode,VerticalShort}.tsx  src/lib/{format,layout}.ts
            public/episodes/<slug>/   ← narration MP3s + a copy of episode.json (staticFile root)
episodes/   sample-pilot/episode.json  <slug>/{episode.json,claims_to_verify.md,main_16x9.mp4,short_9x16.mp4}
tests/      offline_selftest.py
```

`remotion/src/types/episode.ts` and `pipeline/schemas.py` define the same schema; change both together.

## Notes on API choices

- **Claude:** `client.beta.messages.stream(..., output_format=EpisodeDraft)` turns the Pydantic model into a JSON schema with the SDK's `transform_schema` and sends it as `output_config.format`, so the response is schema-valid and parsed back into Pydantic. Adaptive thinking at `effort: "high"`. Server-side refusal fallback (`fallbacks: "default"`) is on.
- **ElevenLabs:** `eleven_v4` is served through the **Text to Dialogue** API (`client.text_to_dialogue.convert`), not `text_to_speech.convert`. Its continuity fields are `previous_text` / `future_text` (max 100 characters each), which the pipeline fills from the neighbouring scenes. Set `--tts-model eleven_multilingual_v2` (or another TTS model) to use `text_to_speech.convert` with full `previous_text` / `next_text` instead.
- **Design system:** `remotion/src/theme.ts` holds the light/dark tokens, safe zones (80 px on 16:9; 64 px sides and 180 px top/bottom on 9:16, plus a caption band) and `SETTLE_FRAMES = 40`. Primary chart animation settles by frame 40. A slow scale drift and point/bar pulses keep every scene moving.
