# lyria-cli

Command-line tool for Google DeepMind **Lyria** music generation (`lyria-4`, `lyria-3.5`, `lyria-3-clip-preview`) via the Gemini Interactions API (`google-genai>=3.6.0`), with built-in per-call and monthly cost tracking.

## Install

```bash
uv tool install -e .
```

## API Key Configuration

Resolved automatically in order (never printed in output):

1. `LYRIA_API_KEY` environment variable
2. `GEMINI_API_KEY` environment variable
3. `~/.config/lyria-cli/.env` (supports `GEMINI_API_KEY=...`, `LYRIA_API_KEY=...`, and optional `LYRIA_MONTHLY_BUDGET_USD=...`)

Example `~/.config/lyria-cli/.env`:

```bash
GEMINI_API_KEY="your-paid-gemini-api-key"
LYRIA_MONTHLY_BUDGET_USD="10"
```

## Pricing

- `lyria-4`: `$0.10` / call (45s–5min, 48 kHz MP3 or WAV, instrumental audio reference, multi-turn edit)
- `lyria-3.5`: `$0.08` / call (full-length, 44.1 kHz MP3, text + up to 10 images)
- `lyria-3-clip-preview`: `$0.04` / call (30s clip, 44.1 kHz MP3, text + images)

Every call records spend in `~/.config/lyria-cli/ledger.jsonl` and prints a cost summary (this call, today, this month, all-time). Optionally set `LYRIA_MONTHLY_BUDGET_USD` to enforce a monthly cap.

## Usage

```bash
lyria doctor
lyria models
lyria cost
lyria history

# Dry run (validates inputs and shows cost without calling API)
lyria generate "45-second warm lofi piano beat at 80 BPM, instrumental only" --dry-run

# Generate with Lyria 4 (MP3 default or WAV)
lyria generate "45-second upbeat funk-soul song about catching the last train" -o train.mp3
lyria generate "45-second solo nylon guitar in E minor, instrumental only" -f wav -o guitar.wav

# Multi-turn edit on the last generated song
lyria edit last "Between 0:20 and 0:35, replace the synth lead with a saxophone solo"

# Style / timeline conditioning from a purely instrumental reference
lyria generate "Compose a 60s bossa nova using this chord progression" --ref-audio sketch.wav

# Image-to-music (requires lyria-3.5 or lyria-3-clip-preview)
lyria generate "Joyful acoustic soundtrack matching this scene" -m lyria-3.5 --image photo.jpg
```
